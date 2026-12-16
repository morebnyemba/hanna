# whatsappcrm_backend/flows/actions.py

import logging
import random
import uuid
import re
from django.db.models import Sum, F, ExpressionWrapper, DecimalField
from django.conf import settings
from django.utils import timezone
from decimal import Decimal, InvalidOperation
from typing import Dict, Any, List
from .services import flow_action_registry
from conversations.models import Contact
from customer_data.models import CustomerProfile, Order, OrderItem
from products_and_services.models import Product # Assuming this is the new generic product model

logger = logging.getLogger(__name__)

def update_lead_score(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    A custom flow action to update a lead's score on their CustomerProfile.

    Params expected from flow config:
    - score_to_add (int): The number of points to add (can be negative).
    - reason (str): The reason for the score change, for logging.
    """
    score_to_add = params.get('score_to_add', 0)
    reason = params.get('reason', 'Score updated by flow')

    if not isinstance(score_to_add, int):
        logger.warning(f"Lead scoring for contact {contact.id} skipped: 'score_to_add' was not an integer.")
        return []

    profile, created = CustomerProfile.objects.get_or_create(contact=contact)
    if created:
        logger.info(f"Created CustomerProfile for contact {contact.id} during lead scoring.")
    
    # Ensure lead_score is an integer before performing arithmetic
    current_score = getattr(profile, 'lead_score', 0)
    if not isinstance(current_score, int):
        current_score = 0

    profile.lead_score = current_score + score_to_add
    profile.save(update_fields=['lead_score'])

    logger.info(f"Updated lead score for contact {contact.id} by {score_to_add}. New score: {profile.lead_score}. Reason: {reason}")
    
    return [] # This action does not return any messages to the user

def create_order_from_context(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Creates an Order record based on data collected in the flow context.

    Params expected from flow config:
    - product_id_context_var (str): The name of the context variable holding the product ID.
    - order_name_template (str): A Jinja2 template for the order name.
    - amount_context_var (str): The name of the context variable holding the deal amount.
    - stage (str): The initial stage for the opportunity (e.g., 'qualification').
    """
    product_id_var = params.get('product_id_context_var', 'selected_product_id')
    name_template = params.get('order_name_template', 'New Order for {{ contact.name }}')
    amount_var = params.get('amount_context_var', 'selected_product_details.price')
    initial_stage = params.get('stage', Order.Stage.QUALIFICATION)

    # Import locally to prevent circular dependency issues
    from .services import _get_value_from_context_or_contact, _resolve_value
    
    product_id = _get_value_from_context_or_contact(product_id_var, context, contact)
    order_name = _resolve_value(name_template, context, contact)
    amount = _get_value_from_context_or_contact(amount_var, context, contact)

    if not product_id:
        logger.warning(f"Could not create order for contact {contact.id}: Product ID not found in context variable '{product_id_var}'.")
        return []

    try:
        # Use the new generic Product model
        product = Product.objects.get(pk=product_id)
    except Product.DoesNotExist:
        logger.error(f"Could not create order for contact {contact.id}: Product with ID {product_id} does not exist.")
        return []

    customer_profile, created = CustomerProfile.objects.get_or_create(contact=contact)
    if created:
        logger.info(f"Created CustomerProfile for contact {contact.id} while creating order.")

    order, order_created = Order.objects.get_or_create(
        customer=customer_profile,
        name=order_name, # Use the resolved name
        defaults={
            'stage': initial_stage,
            'amount': amount or product.price, # Use product price as a fallback
            'currency': getattr(product, 'currency', 'USD')
        }
    )

    if order_created:
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=1, # Assume quantity is 1 for this simpler action
            unit_price=product.price
        )
        logger.info(f"Created new order '{order.name}' (ID: {order.id}) and OrderItem for contact {contact.id}.")
        context['created_order_id'] = str(order.id) # Save ID back to context

    return [] # This action does not return any messages to the user

def create_order(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Custom flow action to create or update an Order in the CRM.
    This action creates an Order and a corresponding OrderItem.

    Expected params from the flow step's config:
    - order_name or order_name_template (str): The resolved name for the order.
    - amount (str or float): The estimated value of the order.
    - product_sku (str): The SKU of the main product for this opportunity.
    - line_item_skus (list): A list of SKUs for order items. If provided, `product_sku` is added to this list.
    - quantity (int, optional): The quantity of the product. Defaults to 1. (Used if only product_sku is provided)
    - stage (str, optional): The initial stage for the opportunity (e.g., 'qualification'). Defaults to 'qualification'.
    - save_order_id_to (str, optional): Context variable to save the new order's ID to.
    """
    actions_to_perform = []
    try:
        customer_profile = getattr(contact, 'customer_profile', None)
        if not customer_profile:
            logger.warning(f"Cannot create order for contact {contact.id}: CustomerProfile does not exist.")
            return actions_to_perform

        # Get required parameters from the action config (already resolved by the flow service)
        name = params.get('order_name') or params.get('order_name_template')
        amount_str = params.get('amount')
        product_sku = params.get('product_sku')
        line_item_skus = params.get('line_item_skus', [])
        stage = params.get('stage', Order.Stage.QUALIFICATION)

        all_skus = []
        if product_sku:
            all_skus.append(product_sku)
        if isinstance(line_item_skus, list):
            all_skus.extend(line_item_skus)
        
        unique_skus = list(set(all_skus))

        if not name or not unique_skus:
            logger.error(f"Action 'create_order' for contact {contact.id} is missing required params (order_name, and at least one of product_sku/line_item_skus). Params: {params}")
            return actions_to_perform

        # Fetch all products at once
        products = Product.objects.filter(sku__in=unique_skus)
        product_map = {p.sku: p for p in products}
        
        total_amount = Decimal('0.0')
        if not amount_str: # Calculate amount from products if not provided
            for sku in unique_skus:
                if sku in product_map:
                    total_amount += product_map[sku].price
        else:
            try:
                total_amount = Decimal(amount_str)
            except (InvalidOperation, TypeError):
                logger.error(f"Action 'create_order' for contact {contact.id} received an invalid amount: '{amount_str}'. Defaulting to calculated amount.")
                total_amount = sum(p.price for p in products)

        # Ensure the final name includes customer info for uniqueness if it's a generic name
        final_order_name = f"{name} - {customer_profile.company or contact.name or contact.whatsapp_id}"

        order, created = Order.objects.get_or_create(
            customer=customer_profile, name=final_order_name,
            defaults={'stage': stage, 'amount': total_amount, 'assigned_agent': customer_profile.assigned_agent}
        )

        if created:
            for sku in unique_skus:
                if sku in product_map:
                    OrderItem.objects.create(order=order, product=product_map[sku], quantity=1, unit_price=product_map[sku].price)
                else:
                    logger.warning(f"SKU {sku} not found while creating order items for order {order.id}")
            logger.info(f"Created new Order (ID: {order.id}) for customer {customer_profile.pk} via 'create_order' action.")
        else:
            logger.info(f"Order (ID: {order.id}) with name '{final_order_name}' already existed for customer {customer_profile.pk}. Not creating a new one.")

        if save_to_var := params.get('save_order_id_to'):
            context[save_to_var] = str(order.id)
    except Exception as e:
        logger.error(f"Error in 'create_order' action for contact {contact.id}: {e}", exc_info=True)
    
    return actions_to_perform

def generate_unique_order_number_action(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Generates a unique 5-digit order number and saves it to the context.

    Params expected from flow config:
    - save_to_variable (str): The context variable name to save the number to.
    """
    save_to_variable = params.get('save_to_variable')
    if not save_to_variable:
        logger.error(f"Action 'generate_unique_order_number' for contact {contact.id} is missing 'save_to_variable' in params.")
        return []

    while True:
        order_num = str(random.randint(10000, 99999))
        if not Order.objects.filter(order_number=order_num).exists():
            break
    
    context[save_to_variable] = order_num
    logger.info(f"Generated unique order number {order_num} for contact {contact.id} and saved to '{save_to_variable}'.")
    
    return [] # This action does not return any messages

def create_order_with_items(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Creates a new Order and associated OrderItems from a list of SKUs.
    This action is designed to always create a new order.

    Expected params from the flow step's config:
    - order_name_template (str): Jinja2 template for the order name.
    - order_number_context_var (str): Context variable holding the unique order number.
    - line_item_skus_context_var (str): Context variable holding a list of product SKUs.
    - stage (str, optional): The initial stage for the order. Defaults to 'prospecting'.
    - save_order_id_to (str, optional): Context variable to save the new order's ID to.
    """
    from .services import _resolve_value
    from django.db import transaction

    order_name_template = params.get('order_name_template')
    order_number_var = params.get('order_number_context_var')
    line_item_skus_var = params.get('line_item_skus_context_var')
    stage = params.get('stage', Order.Stage.PROSPECTING)
    save_to_var = params.get('save_order_id_to')

    if not all([order_name_template, order_number_var, line_item_skus_var]):
        logger.error(f"Action 'create_order_with_items' for contact {contact.id} is missing required params. Skipping.")
        return []

    order_name = _resolve_value(order_name_template, context, contact)
    order_number = context.get(order_number_var)
    line_item_skus = context.get(line_item_skus_var)

    if not order_number or not isinstance(line_item_skus, list):
        logger.error(f"Action 'create_order_with_items' for contact {contact.id}: context variables are missing or have wrong type. Skipping.")
        return []

    customer_profile, _ = CustomerProfile.objects.get_or_create(contact=contact)
    
    products = Product.objects.filter(sku__in=line_item_skus)
    if not products.exists():
        logger.warning(f"No valid products found for SKUs {line_item_skus} in 'create_order_with_items'. Order will be created without items.")

    total_amount = sum(p.price for p in products)

    try:
        with transaction.atomic():
            order = Order.objects.create(
                customer=customer_profile,
                name=order_name,
                order_number=order_number,
                stage=stage,
                amount=total_amount,
                assigned_agent=customer_profile.assigned_agent
            )

            order_items = [
                OrderItem(order=order, product=p, quantity=1, unit_price=p.price)
                for p in products
            ]
            OrderItem.objects.bulk_create(order_items)

            logger.info(f"Created new Order (ID: {order.id}) with {len(order_items)} items for customer {customer_profile.pk} via 'create_order_with_items'.")
            
            if save_to_var:
                context[save_to_var] = str(order.id)

    except Exception as e:
        logger.error(f"Error in 'create_order_with_items' action for contact {contact.id}: {e}", exc_info=True)

    return []

def calculate_order_total(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Calculates the total amount of an order from its items and saves it to context.
    """
    order_id_var = params.get('order_id_context_var')
    save_to_variable = params.get('save_to_variable')

    if not order_id_var or not save_to_variable:
        logger.error(f"Action 'calculate_order_total' for contact {contact.id} is missing required params. Skipping.")
        return []

    order_id = context.get(order_id_var)
    if not order_id:
        logger.error(f"Action 'calculate_order_total': Order ID not found in context variable '{order_id_var}'.")
        return []

    try:
        total = OrderItem.objects.filter(order_id=order_id).aggregate(
            total=Sum(ExpressionWrapper(F('quantity') * F('unit_price'), output_field=DecimalField()))
        )['total'] or Decimal('0.00')
        
        context[save_to_variable] = total
        logger.info(f"Calculated total for order {order_id} as {total}. Saved to '{save_to_variable}'.")

    except Exception as e:
        logger.error(f"Error in 'calculate_order_total' for order {order_id}: {e}", exc_info=True)

    return []

def update_order_fields(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Updates fields on an existing Order instance.
    """
    from .services import _resolve_value

    order_id_var = params.get('order_id_context_var')
    fields_template = params.get('fields_to_update_template')

    if not order_id_var or not fields_template:
        logger.error(f"Action 'update_order_fields' for contact {contact.id} is missing required params. Skipping.")
        return []

    order_id = context.get(order_id_var)
    if not order_id:
        logger.error(f"Action 'update_order_fields': Order ID not found in context variable '{order_id_var}'.")
        return []

    try:
        order = Order.objects.get(id=order_id)
        resolved_fields = _resolve_value(fields_template, context, contact)
        
        update_fields = [field for field in resolved_fields if hasattr(order, field)]
        for field in update_fields:
            setattr(order, field, resolved_fields[field])
        
        if update_fields:
            order.save(update_fields=update_fields)
            logger.info(f"Updated fields {update_fields} for Order {order.id}.")

    except Order.DoesNotExist:
        logger.error(f"Action 'update_order_fields': Order with ID {order_id} not found.")
    except Exception as e:
        logger.error(f"Error in 'update_order_fields' for order {order_id}: {e}", exc_info=True)

    return []

def update_model_instance(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Updates fields on an existing model instance. A more generic version of update_order_fields.
    """
    from .services import _resolve_value
    from django.apps import apps

    app_label = params.get('app_label')
    model_name = params.get('model_name')
    instance_id_template = params.get('instance_id_template')
    fields_to_update_template = params.get('fields_to_update_template')

    if not all([app_label, model_name, fields_to_update_template, instance_id_template]):
        logger.error(f"Action 'update_model_instance' for contact {contact.id} is missing required params. Skipping.")
        return []

    try:
        Model = apps.get_model(app_label, model_name)
        instance_id = _resolve_value(instance_id_template, context, contact)
        
        resolved_fields = _resolve_value(fields_to_update_template, context, contact)
        
        # Validate that fields exist on the model before trying to update
        valid_fields = {f.name for f in Model._meta.get_fields()}
        update_data = {k: v for k, v in resolved_fields.items() if k in valid_fields}
        
        if not update_data:
            logger.warning(f"Action 'update_model_instance': No valid fields to update for {model_name}.")
            return []

        updated_count = Model.objects.filter(pk=instance_id).update(**update_data)
        logger.info(f"Updated {updated_count} instance(s) of {model_name} (PK: {instance_id}) with data: {update_data}.")

    except LookupError:
        logger.error(f"Action 'update_model_instance': Model '{app_label}.{model_name}' not found.")
    except Exception as e:
        logger.error(f"Error in 'update_model_instance' for {model_name}: {e}", exc_info=True)

    return []

def create_order_from_cart(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Creates a new Order and associated OrderItems from a cart stored in the context.
    The cart is expected to be a list of dictionaries, each with 'sku' and 'quantity'.

    Expected params:
    - cart_context_var (str): Context variable holding the cart list.
    - order_name_template (str): Jinja2 template for the order name.
    - order_number_context_var (str): Context variable holding the unique order number.
    - notes_template (str, optional): Jinja2 template for the order notes.
    - stage (str, optional): The initial stage for the order. Defaults to 'closed_won'.
    - payment_status (str, optional): The initial payment status. Defaults to 'pending'.
    - save_order_to (str, optional): Context variable to save the created order object to.
    """
    from .services import _resolve_value
    from django.db import transaction
    from django.forms.models import model_to_dict

    cart_var = params.get('cart_context_var')
    name_template = params.get('order_name_template')
    order_number_var = params.get('order_number_context_var')
    notes_template = params.get('notes_template')
    stage = params.get('stage', Order.Stage.CLOSED_WON)
    payment_status = params.get('payment_status', Order.PaymentStatus.PENDING)
    save_to_var = params.get('save_order_to')

    if not all([cart_var, name_template, order_number_var]):
        logger.error(f"Action 'create_order_from_cart' for contact {contact.id} is missing required params. Skipping.")
        return []

    cart_items = context.get(cart_var)
    order_name = _resolve_value(name_template, context, contact)
    order_number = context.get(order_number_var)

    if not order_number or not isinstance(cart_items, list) or not cart_items:
        logger.error(f"Action 'create_order_from_cart' for contact {contact.id}: context variables invalid or cart is empty. Skipping.")
        return []

    customer_profile, _ = CustomerProfile.objects.get_or_create(contact=contact)
    
    skus_in_cart = [item.get('sku') for item in cart_items if item.get('sku')]
    products = Product.objects.filter(sku__in=skus_in_cart)
    product_map = {p.sku: p for p in products}

    if not products.exists():
        logger.warning(f"No valid products found for SKUs in cart for 'create_order_from_cart'. Order will not be created.")
        return []

    order_notes = _resolve_value(notes_template, context, contact) if notes_template else ""

    try:
        with transaction.atomic():
            # The 'amount' will be calculated automatically by the signal handler
            # after OrderItems are created. We initialize it to 0.
            order = Order.objects.create(
                customer=customer_profile, name=order_name, order_number=order_number,
                stage=stage, payment_status=payment_status, amount=Decimal('0.00'),
                notes=order_notes, assigned_agent=customer_profile.assigned_agent
            )

            order_items_to_create = []
            for item in cart_items:
                sku, quantity = item.get('sku'), item.get('quantity', 1)
                if sku in product_map:
                    product = product_map[sku]
                    order_items_to_create.append(OrderItem(order=order, product=product, quantity=quantity, unit_price=product.price))
            
            OrderItem.objects.bulk_create(order_items_to_create)
            logger.info(f"Created new Order (ID: {order.id}) with {len(order_items_to_create)} items for customer {customer_profile.pk} via 'create_order_from_cart'.")
            
            if save_to_var:
                order.refresh_from_db() # The signal updates the amount, so we need to get the latest value.
                context[save_to_var] = model_to_dict(order, fields=['id', 'order_number', 'name', 'amount'])

    except Exception as e:
        logger.error(f"Error in 'create_order_from_cart' action for contact {contact.id}: {e}", exc_info=True)

    return []

def checkout_cart_for_contact(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Creates an Order from the contact's current Cart (session-based) and clears the cart.
    This enables real-time checkout for AI shopping flows.

    Saves a summary dict to context['order_info'] with id, order_number, amount, currency.
    """
    actions_to_perform: List[Dict[str, Any]] = []
    try:
        from products_and_services.models import Cart, CartItem, Product, Coupon
        from products_and_services.services import recalculate_cart_discount, check_coupon_customer_limit
        from django.db import transaction
        from django.db.models import F
        from decimal import Decimal

        # Find cart by WhatsApp session key
        cart = Cart.objects.filter(session_key=contact.whatsapp_id).first()
        if not cart:
            logger.warning(f"No cart found for contact {contact.id} during checkout.")
            return actions_to_perform

        cart_items = list(cart.items.select_related('product'))
        if not cart_items:
            logger.warning(f"Empty cart for contact {contact.id} during checkout.")
            return actions_to_perform

        customer_profile, _ = CustomerProfile.objects.get_or_create(contact=contact)

        # Derive currency from first item or default
        currency = getattr(settings, 'DEFAULT_CURRENCY', 'USD')
        if cart_items and cart_items[0].product.currency:
            currency = cart_items[0].product.currency

        # Generate unique order number
        order_num = None
        max_retries = 100
        for _ in range(max_retries):
            candidate = f"AI-{random.randint(10000, 99999)}"
            if not Order.objects.filter(order_number=candidate).exists():
                order_num = candidate
                break
        if not order_num:
            order_num = f"AI-{str(uuid.uuid4().hex[:8]).upper()}"

        # Calculate total
        subtotal = Decimal('0.00')
        for ci in cart_items:
            unit_price = ci.product.price or Decimal('0.00')
            subtotal += unit_price * ci.quantity

        order_notes = f"Order placed via AI Shopping Assistant. Contact: {contact.whatsapp_id}"

        with transaction.atomic():
            # Lock the Product rows so a concurrent checkout can't decrement the
            # same stock below zero.
            locked_products = {
                p.id: p for p in Product.objects.select_for_update().filter(
                    id__in=[ci.product_id for ci in cart_items]
                )
            }

            # Lock the coupon (if any) and re-validate against live state - the
            # cart's stored coupon/discount_amount may be stale if the coupon or
            # cart contents changed since it was applied. Unlike the web
            # storefront checkout, there's no interactive way to ask the user to
            # remove an invalid coupon mid-chat, so an expired/limit-reached
            # coupon just silently drops the discount rather than blocking the
            # order outright.
            coupon_at_checkout = None
            if cart.coupon_id:
                candidate_coupon = Coupon.objects.select_for_update().get(pk=cart.coupon_id)
                valid, _ = candidate_coupon.is_valid()
                allowed, _ = check_coupon_customer_limit(candidate_coupon, customer_profile)
                under_cap = candidate_coupon.max_uses is None or candidate_coupon.uses < candidate_coupon.max_uses
                if valid and allowed and under_cap:
                    coupon_at_checkout = candidate_coupon
                else:
                    logger.warning(f"Coupon {candidate_coupon.code} no longer usable at checkout for contact {contact.id}; dropping discount.")

            discount_amount = recalculate_cart_discount(coupon_at_checkout, cart_items, subtotal)
            total_amount = max(Decimal('0.00'), subtotal - discount_amount)
            if coupon_at_checkout and discount_amount > 0:
                order_notes += f" Coupon applied: {coupon_at_checkout.code} (-{discount_amount} {currency})."

            order = Order.objects.create(
                customer=customer_profile,
                name=f"AI Shopping Order for {contact.name or contact.whatsapp_id}",
                order_number=order_num,
                stage=Order.Stage.CLOSED_WON,
                payment_status=Order.PaymentStatus.PENDING,
                amount=total_amount,
                currency=currency,
                notes=order_notes,
                assigned_agent=customer_profile.assigned_agent
            )

            order_items_to_create = []
            oversold_notes = []
            for ci in cart_items:
                unit_price = ci.product.price or Decimal('0.00')
                order_items_to_create.append(OrderItem(
                    order=order,
                    product=ci.product,
                    quantity=ci.quantity,
                    unit_price=unit_price,
                    total_amount=unit_price * ci.quantity
                ))

                product = locked_products.get(ci.product_id, ci.product)
                if product.stock_quantity < ci.quantity:
                    oversold_notes.append(f"{product.name}: ordered {ci.quantity}, only {product.stock_quantity} in stock.")
                    Product.objects.filter(pk=product.pk).update(stock_quantity=0)
                else:
                    Product.objects.filter(pk=product.pk).update(stock_quantity=F('stock_quantity') - ci.quantity)

            if order_items_to_create:
                OrderItem.objects.bulk_create(order_items_to_create)

            if oversold_notes:
                order.notes = (order.notes or '') + "\n\n⚠️ STOCK SHORTFALL:\n" + "\n".join(oversold_notes)
                order.save(update_fields=['notes'])
                logger.warning(f"Order {order.order_number} oversold: {'; '.join(oversold_notes)}")

            # Record coupon redemption (row already locked and re-validated above,
            # so this increment can't race past max_uses) and clear cart after checkout.
            if coupon_at_checkout:
                Coupon.objects.filter(pk=coupon_at_checkout.pk).update(uses=F('uses') + 1)
            CartItem.objects.filter(cart=cart).delete()
            cart.coupon = None
            cart.discount_amount = 0
            cart.save(update_fields=['coupon', 'discount_amount'])

            context['order_info'] = {
                'id': str(order.id),
                'order_number': order.order_number,
                'amount': str(order.amount),
                'currency': order.currency,
            }

        logger.info(f"Created order {order_num} from cart for contact {contact.id} and cleared cart.")

    except Exception as e:
        logger.error(f"Error during checkout_cart_for_contact for contact {contact.id}: {e}", exc_info=True)

    return actions_to_perform

def generate_unique_assessment_id_action(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Generates a unique 6-digit assessment ID and saves it to the context.
    """
    from customer_data.models import SiteAssessmentRequest
    save_to_variable = params.get('save_to_variable')
    if not save_to_variable:
        logger.error(f"Action 'generate_unique_assessment_id' for contact {contact.id} is missing 'save_to_variable' in params.")
        return []

    while True:
        assessment_num = str(random.randint(100000, 999999))
        if not SiteAssessmentRequest.objects.filter(assessment_id=assessment_num).exists():
            break
    
    context[save_to_variable] = assessment_num
    logger.info(f"Generated unique assessment ID {assessment_num} for contact {contact.id} and saved to '{save_to_variable}'.")
    
    return []

def generate_unique_claim_id_action(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Generates a unique warranty claim ID with format WC-XXXXXX and saves it to the context.
    """
    from warranty.models import WarrantyClaim
    save_to_variable = params.get('save_to_variable', 'generated_claim_id')
    prefix = params.get('prefix', 'WC')
    length = params.get('length', 6)
    
    while True:
        if length == 6:
            claim_num = f"{prefix}-{random.randint(100000, 999999)}"
        else:
            claim_num = f"{prefix}-{random.randint(10**(length-1), 10**length - 1)}"
        
        if not WarrantyClaim.objects.filter(claim_id=claim_num).exists():
            break
    
    context[save_to_variable] = claim_num
    logger.info(f"Generated unique claim ID {claim_num} for contact {contact.id} and saved to '{save_to_variable}'.")
    
    return []

def create_placeholder_order(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Creates a placeholder Order with just an order number.
    Used by the super-admin simple order creation flow.
    """
    order_number = params.get('order_number')

    if not order_number:
        logger.error(f"Action 'create_placeholder_order' by admin {contact.whatsapp_id} is missing order_number. Skipping.")
        return []

    try:
        # Use get_or_create to avoid creating duplicates if the same number is sent twice.
        order, created = Order.objects.get_or_create(
            order_number=order_number,
            defaults={
                'name': f"Placeholder for Order #{order_number}",
                'stage': Order.Stage.PROSPECTING,
                'payment_status': Order.PaymentStatus.PAID,
                # customer and amount are allowed to be null now
            }
        )
        if created:
            logger.info(f"Admin {contact.whatsapp_id} created placeholder order #{order_number}.")
        else:
            logger.info(f"Admin {contact.whatsapp_id} attempted to create order #{order_number}, but it already exists.")

    except Exception as e:
        logger.error(f"Error in 'create_placeholder_order': {e}", exc_info=True)

    return []

def normalize_order_number(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Normalizes an order number from various formats (e.g., 12345/PO, PO/12345, 12345)
    to a consistent format (e.g., 12345/PO).

    Expected params:
    - input_variable (str): The context variable holding the raw order number.
    - output_variable (str): The context variable to save the normalized number to.
    - default_suffix (str, optional): The suffix to add if none is present. Defaults to 'PO'.
    """
    import re
    input_var = params.get('input_variable')
    output_var = params.get('output_variable')
    default_suffix = params.get('default_suffix', 'PO')

    if not input_var or not output_var:
        logger.error(f"Action 'normalize_order_number' for contact {contact.id} is missing required params. Skipping.")
        return []

    raw_order_number = context.get(input_var)
    if not isinstance(raw_order_number, str):
        logger.warning(f"Input for 'normalize_order_number' is not a string: {raw_order_number}. Skipping.")
        context[output_var] = raw_order_number
        return []

    # Extract all numbers and all letters
    numbers = "".join(re.findall(r'\d+', raw_order_number))
    letters = "".join(re.findall(r'[a-zA-Z]+', raw_order_number)).upper()

    if not numbers:
        logger.warning(f"Could not extract numeric part from order number '{raw_order_number}'. Passing it through.")
        context[output_var] = raw_order_number
        context['is_order_number_valid'] = False
        return []

    # Use extracted letters if present, otherwise use the default suffix
    suffix = letters if letters else default_suffix
    
    normalized_order_number = f"{numbers}/{suffix}"
    
    context[output_var] = normalized_order_number
    context['is_order_number_valid'] = True
    logger.info(f"Normalized order number '{raw_order_number}' to '{normalized_order_number}' and saved to '{output_var}'.")

    return []


def send_catalog_message(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Sends a WhatsApp catalog message that allows users to browse and shop from the product catalog.
    This opens the WhatsApp catalog UI for the user.

    Expected params:
    - body_text (str): Main text body of the message.
    - footer_text (str, optional): Footer text.
    - thumbnail_product_retailer_id (str, optional): SKU of the product to show as thumbnail.
    
    Note: Headers are not supported for catalog_message type per Meta API documentation.
    """
    from .services import _resolve_value
    from meta_integration.models import MetaAppConfig
    
    body_text = params.get('body_text', 'Browse our product catalog and shop now!')
    footer_text = params.get('footer_text')
    thumbnail_product_retailer_id = params.get('thumbnail_product_retailer_id')
    
    # Resolve templates
    body_text = _resolve_value(body_text, context, contact)
    if footer_text:
        footer_text = _resolve_value(footer_text, context, contact)
    if thumbnail_product_retailer_id:
        thumbnail_product_retailer_id = _resolve_value(thumbnail_product_retailer_id, context, contact)
    
    # Get catalog ID from active config
    try:
        active_config = MetaAppConfig.objects.get_active_config()
        catalog_id = active_config.catalog_id
        if not catalog_id:
            logger.error(f"Cannot send catalog message: No catalog_id configured for active MetaAppConfig.")
            return []
    except MetaAppConfig.DoesNotExist:
        logger.error(f"Cannot send catalog message: No active MetaAppConfig found.")
        return []

    # Build the interactive catalog message payload
    interactive_payload = {
        "type": "catalog_message",
        "body": {"text": body_text},
        "action": {
            "name": "catalog_message"
        }
    }
    
    # Only add parameters if thumbnail is specified
    if thumbnail_product_retailer_id:
        interactive_payload["action"]["parameters"] = {
            "thumbnail_product_retailer_id": thumbnail_product_retailer_id
        }
    
    # Note: Headers are not supported for catalog_message type per Meta API documentation.
    # Removed header support to fix Meta API error #131009 (typo in original error message):
    # "The parameter interactive['header'] is not allows for catalog messages."
    if footer_text:
        interactive_payload["footer"] = {"text": footer_text}

    actions_to_perform = [{
        'type': 'send_whatsapp_message',
        'recipient_wa_id': contact.whatsapp_id,
        'message_type': 'interactive',
        'data': interactive_payload
    }]
    
    logger.info(f"Queued catalog message for contact {contact.id}.")
    return actions_to_perform


# WhatsApp multi-product (product_list) message limits.
MPM_MAX_ITEMS = 30
MPM_MAX_SECTIONS = 10
MPM_SECTION_TITLE_MAX = 24


def _shop_url(section_key: str = '') -> str:
    base = getattr(settings, 'SHOP_PUBLIC_URL', 'https://hanna.co.zw/shop').rstrip('/')
    return f"{base}/{section_key}" if section_key else base


def build_section_product_list_payload(section_key: str, catalog_id: str):
    """
    Build an interactive `product_list` payload for one shop section, or
    return None when the section has no products in the WhatsApp catalogue.

    Only products that are active, published, have a SKU (the catalogue's
    retailer_id) and have been synced to Meta are included: a single unknown
    retailer_id makes Meta reject the whole message. Featured and in-stock
    products come first; items are grouped into sections by sub-category.
    """
    from products_and_services.sections import SHOP_SECTIONS, category_ids_for_sections

    spec = SHOP_SECTIONS.get(section_key)
    if spec is None or not catalog_id:
        return None

    candidates = list(
        Product.objects.filter(
            category_id__in=category_ids_for_sections([section_key]),
            is_active=True, published=True,
        )
        .exclude(sku__isnull=True).exclude(sku='')
        .exclude(whatsapp_catalog_id__isnull=True).exclude(whatsapp_catalog_id='')
        .select_related('category')
        .order_by('-featured', F('stock_quantity').desc(nulls_last=True), 'name')
    )
    total = len(candidates)
    if total == 0:
        return None
    # Out-of-stock items only if nothing in stock fills the slots.
    in_stock = [p for p in candidates if (p.stock_quantity or 0) > 0]
    out_of_stock = [p for p in candidates if (p.stock_quantity or 0) <= 0]
    chosen = (in_stock + out_of_stock)[:MPM_MAX_ITEMS]

    groups: Dict[str, List[str]] = {}
    for product in chosen:
        title = (product.category.name if product.category else spec['name'])[:MPM_SECTION_TITLE_MAX]
        groups.setdefault(title, []).append(product.sku)
    if len(groups) > MPM_MAX_SECTIONS:
        keep = list(groups.items())[:MPM_MAX_SECTIONS - 1]
        rest = [sku for _, skus in list(groups.items())[MPM_MAX_SECTIONS - 1:] for sku in skus]
        groups = dict(keep)
        groups['More'] = groups.get('More', []) + rest

    body = f"Here are our top {spec['name'].lower()} picks. Tap a product for details and add it to your cart."
    if total > len(chosen):
        body += f"\n\nShowing {len(chosen)} of {total}. See them all: {_shop_url(section_key)}"

    return {
        "type": "product_list",
        "header": {"type": "text", "text": f"{spec['name']} — Pfungwa"[:60]},
        "body": {"text": body},
        "footer": {"text": "Type 'menu' for the main menu"},
        "action": {
            "catalog_id": catalog_id,
            "sections": [
                {"title": title, "product_items": [{"product_retailer_id": sku} for sku in skus]}
                for title, skus in groups.items()
            ],
        },
    }


def send_section_products(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Send the products of one shop section (solar, appliances, phones, ...) as
    a WhatsApp product list. Falls back to a text message linking the section
    on the website when nothing in that section is in the WhatsApp catalogue.

    Expected params:
    - section (str): a key of products_and_services.sections.SHOP_SECTIONS.
    """
    from meta_integration.models import MetaAppConfig
    from products_and_services.sections import SHOP_SECTIONS

    section_key = str(params.get('section') or '').strip().lower()
    spec = SHOP_SECTIONS.get(section_key)
    if spec is None:
        logger.error("send_section_products: unknown section %r for contact %s", section_key, contact.id)
        return []

    catalog_id = None
    try:
        catalog_id = MetaAppConfig.objects.get_active_config().catalog_id
    except MetaAppConfig.DoesNotExist:
        logger.warning("send_section_products: no active MetaAppConfig; using website fallback.")

    payload = build_section_product_list_payload(section_key, catalog_id) if catalog_id else None
    if payload is not None:
        logger.info("Queued %s product list for contact %s.", section_key, contact.id)
        return [{
            'type': 'send_whatsapp_message',
            'recipient_wa_id': contact.whatsapp_id,
            'message_type': 'interactive',
            'data': payload,
        }]

    return [{
        'type': 'send_whatsapp_message',
        'recipient_wa_id': contact.whatsapp_id,
        'message_type': 'text',
        'data': {
            'body': (
                f"Browse our {spec['name']} range here: {_shop_url(section_key)}\n\n"
                "Prefer to chat? Reply with what you're looking for and our team will help. "
                "Type 'menu' to return to the main menu."
            ),
            'preview_url': True,
        },
    }]


def process_cart_order(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Processes a cart/order received from WhatsApp catalog.
    The cart data should be in the context under the variable specified.
    Creates an Order and associated OrderItems from the cart.

    Expected params:
    - cart_context_var (str): Context variable containing the cart data from WhatsApp.
    - order_name_template (str, optional): Template for order name.
    - save_order_to (str, optional): Context variable to save created order info.
    """
    from .services import _resolve_value
    from django.db import transaction
    from django.db.models import F
    from django.forms.models import model_to_dict

    cart_var = params.get('cart_context_var', 'whatsapp_order_data')
    name_template = params.get('order_name_template', 'WhatsApp Order for {{ contact.name }}')
    save_to_var = params.get('save_order_to')
    
    cart_data = context.get(cart_var)
    if not cart_data:
        logger.warning(f"No cart data found in context variable '{cart_var}' for contact {contact.id}.")
        return []
    
    # Extract product items from the WhatsApp order structure
    # WhatsApp order format: {"product_items": [{"product_retailer_id": "SKU", "quantity": 1, "item_price": 100, "currency": "USD"}]}
    product_items = cart_data.get('product_items', [])
    if not product_items:
        logger.warning(f"No product items in cart data for contact {contact.id}.")
        return []
    
    order_name = _resolve_value(name_template, context, contact)
    customer_profile, _ = CustomerProfile.objects.get_or_create(contact=contact)
    
    # Get products by their retailer_id (SKU). Row-locked so concurrent checkouts
    # can't both decrement the same stock past zero.
    skus = [item.get('product_retailer_id') for item in product_items if item.get('product_retailer_id')]

    try:
        with transaction.atomic():
            products = Product.objects.select_for_update().filter(sku__in=skus)
            product_map = {p.sku: p for p in products}

            if not product_map:
                logger.warning(f"No valid products found for SKUs {skus} in WhatsApp order.")
                return []

            # Generate order number with retry limit
            order_num = None
            max_retries = 100
            for _ in range(max_retries):
                candidate = f"WA-{random.randint(10000, 99999)}"
                if not Order.objects.filter(order_number=candidate).exists():
                    order_num = candidate
                    break

            if not order_num:
                # Fall back to UUID-based number if random attempts exhausted
                order_num = f"WA-{str(uuid.uuid4().hex[:8]).upper()}"

            # Calculate total using the authoritative DB price, not whatever price
            # the WhatsApp catalog payload happens to report.
            total_amount = Decimal('0.00')
            for item in product_items:
                sku = item.get('product_retailer_id')
                quantity = item.get('quantity', 1)
                product = product_map.get(sku)
                unit_price = product.price if product else Decimal(str(item.get('item_price', 0)))
                total_amount += unit_price * quantity

            order = Order.objects.create(
                customer=customer_profile,
                name=order_name,
                order_number=order_num,
                stage=Order.Stage.CLOSED_WON,
                payment_status=Order.PaymentStatus.PENDING,
                amount=total_amount,
                currency=product_items[0].get('currency', 'USD') if product_items else 'USD',
                notes=f"Order placed via WhatsApp Catalog. Contact: {contact.whatsapp_id}",
                assigned_agent=customer_profile.assigned_agent
            )

            order_items_to_create = []
            oversold_notes = []
            for item in product_items:
                sku = item.get('product_retailer_id')
                quantity = item.get('quantity', 1)

                product = product_map.get(sku)
                if not product:
                    continue

                unit_price = product.price
                order_items_to_create.append(OrderItem(
                    order=order,
                    product=product,
                    quantity=quantity,
                    unit_price=unit_price,
                    total_amount=unit_price * quantity
                ))

                if product.stock_quantity < quantity:
                    oversold_notes.append(f"{product.name}: ordered {quantity}, only {product.stock_quantity} in stock.")
                    Product.objects.filter(pk=product.pk).update(stock_quantity=0)
                else:
                    Product.objects.filter(pk=product.pk).update(stock_quantity=F('stock_quantity') - quantity)

            if order_items_to_create:
                OrderItem.objects.bulk_create(order_items_to_create)

            if oversold_notes:
                order.notes = (order.notes or '') + "\n\n⚠️ STOCK SHORTFALL:\n" + "\n".join(oversold_notes)
                order.save(update_fields=['notes'])
                logger.warning(f"Order {order.order_number} oversold: {'; '.join(oversold_notes)}")

            logger.info(f"Created Order (ID: {order.id}, Number: {order_num}) with {len(order_items_to_create)} items from WhatsApp catalog for contact {contact.id}.")
            
            if save_to_var:
                context[save_to_var] = {
                    'id': str(order.id),
                    'order_number': order.order_number,
                    'name': order.name,
                    'amount': str(order.amount),
                    'currency': order.currency
                }
    
    except Exception as e:
        logger.error(f"Error processing WhatsApp cart order for contact {contact.id}: {e}", exc_info=True)
    
    return []


def initiate_payment_flow(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Initiates a payment flow by sending a WhatsApp flow message for payment.
    Uses the configured WhatsApp payment flow.

    Expected params:
    - order_context_var (str): Context variable containing order details.
    - flow_name (str, optional): Name of the WhatsApp flow to use for payment. Defaults to 'payment_flow'.
    - header_text (str, optional): Header text for the flow message.
    - body_text_template (str, optional): Body text template.
    - cta_text (str, optional): Call-to-action button text.
    """
    from .services import _resolve_value
    from .models import WhatsAppFlow
    from meta_integration.models import MetaAppConfig
    
    order_var = params.get('order_context_var', 'created_order')
    flow_name = params.get('flow_name', 'payment_flow')
    header_text = params.get('header_text', 'Complete Your Payment')
    body_text_template = params.get('body_text_template', 
        'Please complete the payment for your order #{{ order.order_number }}.\n\nTotal Amount: ${{ order.amount }}')
    cta_text = params.get('cta_text', 'Pay Now')
    
    order_data = context.get(order_var)
    if not order_data:
        logger.warning(f"No order data found in context variable '{order_var}' for contact {contact.id}.")
        return []
    
    # Resolve body text with order data in context
    context['order'] = order_data
    body_text = _resolve_value(body_text_template, context, contact)
    header_text = _resolve_value(header_text, context, contact)
    
    # Get the WhatsApp flow
    try:
        active_config = MetaAppConfig.objects.get_active_config()
        whatsapp_flow = WhatsAppFlow.objects.filter(
            name=flow_name,
            meta_app_config=active_config,
            is_active=True,
            sync_status='published'
        ).first()
        
        if not whatsapp_flow or not whatsapp_flow.flow_id:
            logger.warning(f"No published WhatsApp flow found with name '{flow_name}'. Sending text message instead.")
            # Fallback to text message with payment instructions
            return [{
                'type': 'send_whatsapp_message',
                'recipient_wa_id': contact.whatsapp_id,
                'message_type': 'text',
                'data': {'body': f"{body_text}\n\nPlease contact our team to complete your payment."}
            }]
    except MetaAppConfig.DoesNotExist:
        logger.error("No active MetaAppConfig found for payment flow.")
        return []
    
    # Build the interactive flow message
    flow_token = f"payment_{order_data.get('order_number', '')}_{contact.id}"
    
    interactive_payload = {
        "type": "flow",
        "header": {"type": "text", "text": header_text},
        "body": {"text": body_text},
        "action": {
            "name": "flow",
            "parameters": {
                "flow_message_version": "3",
                "flow_token": flow_token,
                "flow_id": whatsapp_flow.flow_id,
                "flow_cta": cta_text,
                "flow_action": "navigate",
                "flow_action_payload": {
                    "screen": "PAYMENT",
                    "data": {
                        "order_number": order_data.get('order_number', ''),
                        "amount": str(order_data.get('amount', '0')),
                        "currency": order_data.get('currency', 'USD')
                    }
                }
            }
        }
    }
    
    actions_to_perform = [{
        'type': 'send_whatsapp_message',
        'recipient_wa_id': contact.whatsapp_id,
        'message_type': 'interactive',
        'data': interactive_payload
    }]
    
    logger.info(f"Queued payment flow message for contact {contact.id}, order {order_data.get('order_number')}.")
    return actions_to_perform


def prompt_payment_method_selection(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Sends an interactive button message to prompt the user to select a payment method.
    
    Expected params:
    - order_context_var (str): Context variable containing order details.
    - header_text (str, optional): Header text for the message.
    - body_text_template (str, optional): Body text template.
    - footer_text (str, optional): Footer text.
    """
    from .services import _resolve_value
    
    order_var = params.get('order_context_var', 'created_order')
    header_text = params.get('header_text', '💳 Select Payment Method')
    body_text_template = params.get('body_text_template', 
        'Your order #{{ order.order_number }} totaling ${{ order.amount }} {{ order.currency }} has been created.\n\n'
        'Please select how you would like to pay:')
    footer_text = params.get('footer_text', 'Tap a button below to proceed')
    
    order_data = context.get(order_var)
    if not order_data:
        logger.warning(f"No order data found in context variable '{order_var}' for contact {contact.id}.")
        return []
    
    # Resolve body text with order data in context
    context['order'] = order_data
    body_text = _resolve_value(body_text_template, context, contact)
    
    # Build interactive button message with payment method options
    interactive_payload = {
        "type": "button",
        "header": {"type": "text", "text": header_text},
        "body": {"text": body_text},
        "footer": {"text": footer_text},
        "action": {
            "buttons": [
                {
                    "type": "reply",
                    "reply": {
                        "id": f"pay_paynow_{order_data.get('order_number', '')}",
                        "title": "💰 Pay with Paynow"
                    }
                },
                {
                    "type": "reply",
                    "reply": {
                        "id": f"pay_manual_{order_data.get('order_number', '')}",
                        "title": "🏦 Manual Payment"
                    }
                }
            ]
        }
    }
    
    actions_to_perform = [{
        'type': 'send_whatsapp_message',
        'recipient_wa_id': contact.whatsapp_id,
        'message_type': 'interactive',
        'data': interactive_payload
    }]
    
    logger.info(f"Queued payment method selection for contact {contact.id}, order {order_data.get('order_number')}.")
    return actions_to_perform


def prompt_paynow_method_selection(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Sends an interactive button message to prompt the user to select a specific Paynow method.
    
    Expected params:
    - order_context_var (str): Context variable containing order details.
    - header_text (str, optional): Header text for the message.
    - body_text_template (str, optional): Body text template.
    """
    from .services import _resolve_value
    
    order_var = params.get('order_context_var', 'created_order')
    header_text = params.get('header_text', '📱 Select Paynow Method')
    body_text_template = params.get('body_text_template', 
        'Please select your preferred mobile money provider. We will also need your email for the receipt and Paynow authorization.')
    
    order_data = context.get(order_var)
    if not order_data:
        logger.warning(f"No order data found in context variable '{order_var}' for contact {contact.id}.")
        return []
    
    context['order'] = order_data
    body_text = _resolve_value(body_text_template, context, contact)
    
    # Build interactive button message with Paynow method options
    interactive_payload = {
        "type": "button",
        "header": {"type": "text", "text": header_text},
        "body": {"text": body_text},
        "action": {
            "buttons": [
                {
                    "type": "reply",
                    "reply": {
                        "id": f"paynow_ecocash_{order_data.get('order_number', '')}",
                        "title": "📞 Ecocash"
                    }
                },
                {
                    "type": "reply",
                    "reply": {
                        "id": f"paynow_onemoney_{order_data.get('order_number', '')}",
                        "title": "💵 OneMoney"
                    }
                },
                {
                    "type": "reply",
                    "reply": {
                        "id": f"paynow_innbucks_{order_data.get('order_number', '')}",
                        "title": "💳 Innbucks"
                    }
                }
            ]
        }
    }
    
    actions_to_perform = [{
        'type': 'send_whatsapp_message',
        'recipient_wa_id': contact.whatsapp_id,
        'message_type': 'interactive',
        'data': interactive_payload
    }]
    
    logger.info(f"Queued Paynow method selection for contact {contact.id}, order {order_data.get('order_number')}.")
    return actions_to_perform


def confirm_payment_method_and_initiate(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Confirms the selected payment method and initiates the appropriate payment flow.
    Updates the order with the selected payment method.
    
    Expected params:
    - order_context_var (str): Context variable containing order details.
    - payment_method_context_var (str): Context variable containing selected payment method.
    """
    from .services import _resolve_value
    from customer_data.models import Order
    
    order_var = params.get('order_context_var', 'created_order')
    payment_method_var = params.get('payment_method_context_var', 'selected_payment_method')
    
    order_data = context.get(order_var)
    payment_method = context.get(payment_method_var)
    
    if not order_data or not payment_method:
        logger.warning(f"Missing order data or payment method for contact {contact.id}.")
        return []
    
    # Update order with payment method
    try:
        order = Order.objects.get(order_number=order_data.get('order_number'))
        order.payment_method = payment_method
        order.save(update_fields=['payment_method'])
        logger.info(f"Updated order {order.order_number} with payment method: {payment_method}")
    except Order.DoesNotExist:
        logger.error(f"Order not found: {order_data.get('order_number')}")
        return []
    
    actions_to_perform = []
    
    # Check if it's a Paynow method (automated) or manual
    from customer_data.payment_utils import is_automated_payment_method, validate_phone_number
    if is_automated_payment_method(payment_method):
        # Automated Paynow payment - actually initiate the payment via Paynow.
        # Previously this branch only told the customer to "check your phone"
        # without ever calling Paynow, so no payment prompt was ever sent.
        method_display_map = {
            'paynow_ecocash': 'Ecocash',
            'paynow_onemoney': 'OneMoney',
            'paynow_innbucks': 'Innbucks'
        }
        paynow_method_type_map = {
            'paynow_ecocash': 'ecocash',
            'paynow_onemoney': 'onemoney',
            'paynow_innbucks': 'innbucks'
        }
        method_display = method_display_map.get(payment_method, 'Paynow')
        paynow_method_type = paynow_method_type_map.get(payment_method, 'ecocash')

        # Store order data back to context for downstream flow steps
        context[order_var] = {
            'id': str(order.id),
            'order_number': order.order_number,
            'amount': str(order.amount),
            'currency': order.currency,
            'payment_method': payment_method
        }

        try:
            from paynow_integration.services import PaynowService
            from customer_data.models import Payment, PaymentStatus
            from decimal import Decimal
            import uuid

            validated_phone = validate_phone_number(contact.whatsapp_id)
            customer_email = (order.customer.email if order.customer else '') or 'mnyemba@hanna.co.zw'
            payment_reference = f"PAY-{order.order_number}-{uuid.uuid4().hex[:8].upper()}"

            paynow_service = PaynowService(ipn_callback_url='/crm-api/paynow/ipn/')
            payment = Payment.objects.create(
                customer=order.customer,
                order=order,
                amount=order.amount,
                currency=order.currency,
                status=PaymentStatus.PENDING,
                payment_method=paynow_method_type,
                provider_transaction_id=payment_reference
            )

            result = paynow_service.initiate_express_checkout_payment(
                amount=Decimal(str(order.amount)),
                reference=payment_reference,
                phone_number=validated_phone,
                email=customer_email,
                paynow_method_type=paynow_method_type,
                description=f"Payment for Order {order.order_number}"
            )

            if result.get('success'):
                payment.poll_url = result.get('poll_url')
                payment.provider_response = result
                payment.save(update_fields=['poll_url', 'provider_response'])
                order.payment_status = Order.PaymentStatus.PENDING
                order.save(update_fields=['payment_status'])

                # Fallback in case the Paynow IPN callback never arrives.
                if payment.poll_url:
                    from django.db import transaction
                    from paynow_integration.tasks import poll_paynow_transaction_status
                    payment_id = str(payment.id)
                    transaction.on_commit(
                        lambda: poll_paynow_transaction_status.apply_async(args=[payment_id], countdown=90)
                    )

                instructions = result.get('instructions') or f"Please check your {method_display} to complete the payment."
                confirmation_msg = (
                    f"✅ *Payment Method Confirmed*\n\n"
                    f"You have selected: *{method_display}*\n\n"
                    f"Order: #{order.order_number}\n"
                    f"Amount: ${order.amount} {order.currency}\n\n"
                    f"{instructions}"
                )
            else:
                payment.status = PaymentStatus.FAILED
                payment.provider_response = result
                payment.save(update_fields=['status', 'provider_response'])
                confirmation_msg = (
                    f"❌ We couldn't start your {method_display} payment.\n\n"
                    f"{result.get('message', 'Please try again or contact support.')}\n\n"
                    f"Order: #{order.order_number}"
                )
        except ValueError as e:
            # validate_phone_number raises ValueError on invalid phone
            logger.error(f"Phone number validation failed for contact {contact.id}: {e}")
            confirmation_msg = (
                f"❌ We couldn't verify your phone number for payment.\n\n"
                f"Please contact our support team to complete your payment.\n"
                f"Order: #{order.order_number}"
            )
        except Exception as e:
            logger.error(f"Error initiating Paynow payment for order {order.order_number}: {e}", exc_info=True)
            confirmation_msg = (
                f"❌ Something went wrong starting your payment.\n\n"
                f"Please try again or contact support.\n"
                f"Order: #{order.order_number}"
            )

        actions_to_perform.append({
            'type': 'send_whatsapp_message',
            'recipient_wa_id': contact.whatsapp_id,
            'message_type': 'text',
            'data': {'body': confirmation_msg}
        })

    else:
        # Manual payment - send instructions
        from customer_data.payment_utils import get_bank_transfer_instructions, get_cash_payment_instructions
        
        if payment_method == 'manual_bank_transfer':
            instructions_msg = get_bank_transfer_instructions(
                order.order_number, 
                str(order.amount), 
                order.currency
            )
        elif payment_method == 'manual_cash':
            instructions_msg = get_cash_payment_instructions(
                order.order_number, 
                str(order.amount), 
                order.currency
            )
        else:
            # Other manual payment method
            instructions_msg = (
                f"✅ *Payment Method Confirmed*\n\n"
                f"You have selected: *Manual Payment*\n\n"
                f"Order: #{order.order_number}\n"
                f"Amount: ${order.amount} {order.currency}\n\n"
                f"Our team will contact you shortly with payment details.\n\n"
                f"Order reference: *{order.order_number}*"
            )
        
        actions_to_perform.append({
            'type': 'send_whatsapp_message',
            'recipient_wa_id': contact.whatsapp_id,
            'message_type': 'text',
            'data': {'body': instructions_msg}
        })
    
    logger.info(f"Confirmed payment method {payment_method} for order {order.order_number}")
    return actions_to_perform


def add_products_to_cart_bulk(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Adds multiple products to the contact's cart at once.
    Used by AI Shopping Assistant to add selected products.
    
    Params expected:
    - product_ids (list): List of product IDs to add to cart
    - quantities (list, optional): List of quantities, defaults to 1 for each
    """
    actions_to_perform = []
    
    try:
        from products_and_services.models import Cart, CartItem
        
        product_ids = params.get('product_ids', [])
        quantities = params.get('quantities', [1] * len(product_ids))
        
        if not product_ids:
            logger.warning(f"No product_ids provided for add_products_to_cart_bulk for contact {contact.id}")
            return actions_to_perform
        
        # Get or create cart for the contact
        # Use contact's whatsapp_id as session_key
        cart, created = Cart.objects.get_or_create(
            session_key=contact.whatsapp_id,
            defaults={'user': getattr(contact, 'user', None)}
        )
        
        added_products = []
        for i, product_id in enumerate(product_ids):
            try:
                product = Product.objects.get(id=product_id)
                quantity = quantities[i] if i < len(quantities) else 1
                
                # Add or update cart item
                cart_item, item_created = CartItem.objects.get_or_create(
                    cart=cart,
                    product=product,
                    defaults={'quantity': quantity}
                )
                
                if not item_created:
                    cart_item.quantity += quantity
                    cart_item.save()
                
                added_products.append(f"{product.name} (x{quantity})")
                logger.info(f"Added {quantity}x {product.name} to cart for contact {contact.id}")
                
            except Product.DoesNotExist:
                logger.error(f"Product with ID {product_id} not found while adding to cart")
                continue
        
        # Save cart info to context
        context['cart_id'] = cart.id
        context['cart_total_items'] = cart.total_items
        context['cart_total_price'] = float(cart.total_price)
        context['added_products'] = added_products
        
    except Exception as e:
        logger.error(f"Error in add_products_to_cart_bulk for contact {contact.id}: {e}", exc_info=True)
    
    return actions_to_perform


def generate_shopping_recommendation_pdf(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Generates a branded PDF recommendation document for products.
    Used when user requests a recommendation instead of purchasing.
    
    Params expected:
    - product_ids (list): List of recommended product IDs
    - user_requirements (str): Description of user's needs
    - ai_analysis (str): AI's analysis and recommendations
    """
    actions_to_perform = []
    
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
        from reportlab.lib.units import inch
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from io import BytesIO
        import os
        from django.conf import settings
        
        product_ids = params.get('product_ids', [])
        user_requirements = params.get('user_requirements', 'Not specified')
        ai_analysis = params.get('ai_analysis', 'Product recommendations based on your requirements.')
        
        # Create PDF in memory
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.75*inch, bottomMargin=0.75*inch)
        story = []
        styles = getSampleStyleSheet()
        
        # Create custom styles
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor=colors.HexColor('#1a4d2e'),
            spaceAfter=12,
            alignment=TA_CENTER
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=16,
            textColor=colors.HexColor('#1a4d2e'),
            spaceAfter=10,
            spaceBefore=15
        )
        
        # Add branding - Title
        story.append(Paragraph("Pfungwa Solar Solutions", title_style))
        story.append(Paragraph("AI-Powered Product Recommendation", styles['Heading3']))
        story.append(Spacer(1, 0.3*inch))
        
        # Add customer info
        story.append(Paragraph("Customer Information", heading_style))
        customer_data = [
            ["Contact:", contact.name or contact.whatsapp_id],
            ["WhatsApp:", contact.whatsapp_id],
            ["Date:", timezone.now().strftime("%Y-%m-%d %H:%M")],
        ]
        customer_table = Table(customer_data, colWidths=[2*inch, 4*inch])
        customer_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(customer_table)
        story.append(Spacer(1, 0.2*inch))
        
        # Add user requirements
        story.append(Paragraph("Your Requirements", heading_style))
        story.append(Paragraph(user_requirements, styles['Normal']))
        story.append(Spacer(1, 0.2*inch))
        
        # Add AI analysis
        story.append(Paragraph("AI Analysis & Recommendations", heading_style))
        story.append(Paragraph(ai_analysis, styles['Normal']))
        story.append(Spacer(1, 0.3*inch))
        
        # Add recommended products
        if product_ids:
            story.append(Paragraph("Recommended Products", heading_style))
            
            products = Product.objects.filter(id__in=product_ids)
            product_data = [["Product", "Description", "Price"]]
            
            total_price = Decimal('0.0')
            # Get default currency from settings or use USD
            currency = getattr(settings, 'DEFAULT_CURRENCY', 'USD')
            for product in products:
                # Use first product's currency as reference
                if product.price and not total_price:
                    currency = product.currency
                
                product_data.append([
                    product.name,
                    (product.description[:80] + '...') if product.description and len(product.description) > 80 else (product.description or 'N/A'),
                    f"{product.price} {product.currency}" if product.price else "Contact for price"
                ])
                # Only add to total if currency matches (avoid mixing currencies)
                if product.price and product.currency == currency:
                    total_price += product.price
            
            # Add total row with detected currency
            product_data.append(["", "Total:", f"{total_price} {currency}"])
            
            product_table = Table(product_data, colWidths=[2*inch, 3*inch, 1.5*inch])
            product_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a4d2e')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 11),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -2), colors.beige),
                ('GRID', (0, 0), (-1, -2), 1, colors.grey),
                ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#d4edda')),
                ('LINEABOVE', (0, -1), (-1, -1), 2, colors.HexColor('#1a4d2e')),
            ]))
            story.append(product_table)
        
        story.append(Spacer(1, 0.3*inch))
        
        # Add footer/contact info
        story.append(Paragraph("Next Steps", heading_style))
        next_steps = """
        To proceed with your order, simply reply to this message with 'ORDER' and we'll guide you through the purchase process.
        For any questions or custom requirements, our team is ready to assist you.
        """
        story.append(Paragraph(next_steps, styles['Normal']))
        story.append(Spacer(1, 0.2*inch))
        
        # Get company details from settings or use defaults
        company_name = getattr(settings, 'COMPANY_NAME', 'Pfungwa Solar Solutions')
        company_tagline = getattr(settings, 'COMPANY_TAGLINE', 'Your trusted partner in renewable energy')
        company_whatsapp = getattr(settings, 'COMPANY_WHATSAPP', '+263 77 123 4567')
        company_email = getattr(settings, 'COMPANY_EMAIL', 'info@pfungwa.co.zw')
        
        footer_text = f"""
        <b>{company_name}</b><br/>
        {company_tagline}<br/>
        WhatsApp: {company_whatsapp} | Email: {company_email}<br/>
        <i>Powered by AI-driven recommendations</i>
        """
        story.append(Paragraph(footer_text, styles['Normal']))
        
        # Build PDF
        doc.build(story)
        
        # Save PDF to media directory
        from django.core.files.base import ContentFile
        pdf_content = buffer.getvalue()
        buffer.close()
        
        # Generate filename using UUID to eliminate path traversal concerns
        # Include contact ID for reference but use UUID for uniqueness and security
        unique_id = uuid.uuid4().hex[:12]  # Use first 12 chars of UUID for brevity
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        filename = f"recommendation_contact{contact.id}_{timestamp}_{unique_id}.pdf"
        filepath = os.path.join(settings.MEDIA_ROOT, 'recommendations', filename)
        
        # Create directory if it doesn't exist
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        
        # Save file
        with open(filepath, 'wb') as f:
            f.write(pdf_content)
        
        # Save path to context
        context['recommendation_pdf_path'] = filepath
        context['recommendation_pdf_url'] = f"{settings.MEDIA_URL}recommendations/{filename}"
        
        logger.info(f"Generated recommendation PDF for contact {contact.id}: {filepath}")
        
    except Exception as e:
        logger.error(f"Error generating recommendation PDF for contact {contact.id}: {e}", exc_info=True)
    
    return actions_to_perform


def confirm_phone_number_for_payment(contact: Contact, context: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Confirms the customer's phone number for payment.
    Asks if they want to use their contact number or provide a different one.
    
    Expected params:
    - order_context_var (str): Context variable containing order details.
    - payment_method_context_var (str): Context variable containing selected payment method.
    """
    from .services import _resolve_value
    
    order_var = params.get('order_context_var', 'created_order')
    payment_method_var = params.get('payment_method_context_var', 'selected_payment_method')
    
    order_data = context.get(order_var)
    payment_method = context.get(payment_method_var)
    
    if not order_data or not payment_method:
        logger.warning(f"Missing order data or payment method for contact {contact.id}.")
        return []
    
    # Store payment info in context for next step
    context['payment_phone_number'] = contact.whatsapp_id
    context['order_for_payment'] = order_data
    context['payment_method_for_payment'] = payment_method
    
    actions_to_perform = []
    
    # Ask user to confirm phone number
    confirmation_message = (
        f"📱 *Confirm Payment Phone Number*\n\n"
        f"Order: #{order_data.get('order_number')}\n"
        f"Amount: ${order_data.get('amount')} {order_data.get('currency')}\n\n"
        f"We'll send the payment prompt to: *{contact.whatsapp_id}*\n\n"
        f"Would you like to:\n"
        f"1️⃣ Use this number\n"
        f"2️⃣ Provide a different number"
    )
    
    # For now, use text message. In future, could be interactive buttons
    actions_to_perform.append({
        'type': 'send_whatsapp_message',
        'recipient_wa_id': contact.whatsapp_id,
        'message_type': 'text',
        'data': {'body': confirmation_message}
    })
    
    logger.info(f"Asked contact {contact.id} to confirm phone number for payment of order {order_data.get('order_number')}")
    return actions_to_perform


# --- Register all custom actions here ---
flow_action_registry.register('update_lead_score', update_lead_score)
flow_action_registry.register('create_order_from_context', create_order_from_context)
flow_action_registry.register('create_order', create_order)
flow_action_registry.register('generate_unique_order_number', generate_unique_order_number_action)
flow_action_registry.register('create_order_with_items', create_order_with_items)
flow_action_registry.register('calculate_order_total', calculate_order_total)
flow_action_registry.register('update_order_fields', update_order_fields)
flow_action_registry.register('update_model_instance', update_model_instance)
flow_action_registry.register('create_order_from_cart', create_order_from_cart)
flow_action_registry.register('checkout_cart_for_contact', checkout_cart_for_contact)
flow_action_registry.register('generate_unique_assessment_id', generate_unique_assessment_id_action)
flow_action_registry.register('generate_unique_claim_id', generate_unique_claim_id_action)
flow_action_registry.register('create_placeholder_order', create_placeholder_order)
flow_action_registry.register('normalize_order_number', normalize_order_number)
flow_action_registry.register('send_catalog_message', send_catalog_message)
flow_action_registry.register('send_section_products', send_section_products)
flow_action_registry.register('process_cart_order', process_cart_order)
flow_action_registry.register('initiate_payment_flow', initiate_payment_flow)
flow_action_registry.register('prompt_payment_method_selection', prompt_payment_method_selection)
flow_action_registry.register('confirm_phone_number_for_payment', confirm_phone_number_for_payment)
flow_action_registry.register('prompt_paynow_method_selection', prompt_paynow_method_selection)
flow_action_registry.register('confirm_payment_method_and_initiate', confirm_payment_method_and_initiate)
flow_action_registry.register('add_products_to_cart_bulk', add_products_to_cart_bulk)
flow_action_registry.register('generate_shopping_recommendation_pdf', generate_shopping_recommendation_pdf)
