"""
Order placement for the online shop.

One function, `place_order`, owns the whole rule set: validate the cart,
lock and re-check stock, re-validate the coupon, price delivery, create the
order with structured delivery details, deduct stock under a time-limited
hold, and clear the cart. Both the new shop checkout endpoint and the legacy
/products/cart/checkout/ endpoint call it, so there is one source of truth.
"""
import logging
import uuid

from django.db import IntegrityError, transaction
from django.db.models import F
from rest_framework import serializers

from ..models import Coupon, DeliveryZone, PickupLocation, Product, ProductVariant
from . import pricing
from .phone import InvalidPhone, normalize_phone
from .reservations import deduct_stock, new_hold_expiry

logger = logging.getLogger(__name__)


class CheckoutError(Exception):
    def __init__(self, message, status=400, field_errors=None, code='invalid'):
        super().__init__(message)
        self.message = message
        self.status = status
        self.field_errors = field_errors or {}
        self.code = code


class CheckoutInputSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255, trim_whitespace=True)
    phone = serializers.CharField(max_length=40)
    email = serializers.EmailField(required=False, allow_blank=True, max_length=254)
    delivery_method = serializers.ChoiceField(
        choices=['delivery', 'collection'], required=False, default='delivery'
    )
    delivery_zone_id = serializers.IntegerField(required=False, allow_null=True)
    pickup_location_id = serializers.IntegerField(required=False, allow_null=True)
    address = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    city = serializers.CharField(required=False, allow_blank=True, max_length=120)
    preferred_delivery_time = serializers.CharField(required=False, allow_blank=True, max_length=60)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate_full_name(self, value):
        if len(value.strip()) < 2:
            raise serializers.ValidationError('Enter your full name.')
        return value.strip()

    def validate_phone(self, value):
        try:
            return normalize_phone(value)
        except InvalidPhone as exc:
            raise serializers.ValidationError(str(exc))


def _fail_validation(errors):
    flat = {k: (v[0] if isinstance(v, list) and v else v) for k, v in errors.items()}
    first = next(iter(flat.values()), 'Please check your details.')
    raise CheckoutError(str(first), field_errors={k: str(v) for k, v in flat.items()})


def resolve_fulfilment(data, *, allow_unzoned=False):
    """Return (method, zone, pickup) after validating against active options."""
    method = data.get('delivery_method') or 'delivery'
    zone = pickup = None
    if method == 'delivery':
        zone_id = data.get('delivery_zone_id')
        active_zones = DeliveryZone.objects.filter(is_active=True)
        if zone_id:
            zone = active_zones.filter(pk=zone_id).first()
            if zone is None:
                raise CheckoutError('That delivery area is no longer available.', field_errors={'delivery_zone_id': 'Choose a delivery area.'})
        elif active_zones.exists() and not allow_unzoned:
            raise CheckoutError('Choose a delivery area.', field_errors={'delivery_zone_id': 'Choose a delivery area.'})
        if not (data.get('address') or '').strip():
            raise CheckoutError('Enter a delivery address.', field_errors={'address': 'Enter a delivery address.'})
    else:
        pickup_id = data.get('pickup_location_id')
        active_pickups = PickupLocation.objects.filter(is_active=True)
        if pickup_id:
            pickup = active_pickups.filter(pk=pickup_id).first()
            if pickup is None:
                raise CheckoutError('That collection point is no longer available.', field_errors={'pickup_location_id': 'Choose a collection point.'})
        elif active_pickups.exists():
            raise CheckoutError('Choose a collection point.', field_errors={'pickup_location_id': 'Choose a collection point.'})
        else:
            raise CheckoutError('Collection is not available right now. Please choose delivery.', field_errors={'delivery_method': 'Collection is not available.'})
    return method, zone, pickup


def cart_lines(cart):
    return list(cart.items.select_related('product', 'product__category', 'variant').order_by('pk'))


def validate_lines_sellable(items):
    """Every line must still be on sale with a price. Raises CheckoutError otherwise."""
    problems = []
    for item in items:
        p = item.product
        if not (p.is_active and p.published):
            problems.append(f'{p.name} is no longer available')
        elif item.variant_id and (not item.variant.is_active or item.variant.product_id != p.pk):
            problems.append(f'{p.name} ({item.variant.name}) is no longer available')
        elif pricing.line_unit_price(item) <= 0:
            problems.append(f'{p.name} has no online price; ask us on WhatsApp')
    if problems:
        raise CheckoutError('Please update your cart: ' + '; '.join(problems) + '.', status=409, code='unavailable')


def _order_number():
    from customer_data.models import Order
    for _ in range(20):
        candidate = f"WA-{uuid.uuid4().hex[:8].upper()}"
        if not Order.objects.filter(order_number=candidate).exists():
            return candidate
    return f"WA-{uuid.uuid4().hex[:12].upper()}"


def _customer_for(full_name, phone, email, address, city):
    from conversations.models import Contact
    from customer_data.models import CustomerProfile
    contact, _ = Contact.objects.get_or_create(whatsapp_id=phone, defaults={'name': full_name})
    profile, _ = CustomerProfile.objects.get_or_create(contact=contact)
    updated = []
    if email and not profile.email:
        profile.email = email
        updated.append('email')
    if address and not profile.address_line_1:
        profile.address_line_1 = address[:255]
        updated.append('address_line_1')
    if city and not profile.city:
        profile.city = city
        updated.append('city')
    if full_name and not profile.get_full_name():
        parts = full_name.split(' ', 1)
        if not profile.first_name:
            profile.first_name = parts[0]
            updated.append('first_name')
        if len(parts) > 1 and not profile.last_name:
            profile.last_name = parts[1]
            updated.append('last_name')
    if updated:
        profile.save(update_fields=updated)
    return profile


def _summary_note(order, items, pickup):
    lines = []
    if order.delivery_method == 'collection':
        lines.append(f"Collection at {pickup.name if pickup else 'store'} by {order.contact_name}, {order.contact_phone}.")
    else:
        where = order.delivery_address + (f", {order.delivery_city}" if order.delivery_city else '')
        zone = f" [{order.delivery_zone.name}]" if order.delivery_zone_id else ' [delivery fee to be confirmed]'
        lines.append(f"Delivery to: {order.contact_name}, {order.contact_phone}, {where}{zone}.")
    if order.preferred_delivery_time:
        lines.append(f"Preferred time: {order.preferred_delivery_time}.")
    if order.delivery_notes:
        lines.append(f"Notes: {order.delivery_notes}")
    if order.discount_amount:
        lines.append(f"Discount: -{order.discount_amount} {order.currency}.")
    return ' '.join(lines)


def find_order_by_idempotency_key(key):
    from customer_data.models import Order
    if not key:
        return None
    return Order.objects.filter(checkout_idempotency_key=key).first()


def place_order(cart, raw_data, *, idempotency_key=None, allow_unzoned=False):
    """
    Create a web-shop order from `cart`. Returns (order, created).

    A repeated call with the same idempotency key returns the original order
    (created=False) instead of charging the customer twice.
    """
    from customer_data.models import Order, OrderItem

    key = (idempotency_key or '').strip()[:64] or None
    existing = find_order_by_idempotency_key(key)
    if existing:
        return existing, False

    serializer = CheckoutInputSerializer(data=raw_data)
    if not serializer.is_valid():
        _fail_validation(serializer.errors)
    data = serializer.validated_data

    items = cart_lines(cart)
    if not items:
        raise CheckoutError('Your cart is empty.', code='empty_cart')
    validate_lines_sellable(items)
    method, zone, pickup = resolve_fulfilment(data, allow_unzoned=allow_unzoned)

    full_name = data['full_name']
    phone = data['phone']
    email = (data.get('email') or '').strip()
    address = (data.get('address') or '').strip() if method == 'delivery' else ''
    city = (data.get('city') or '').strip() if method == 'delivery' else ''
    currency = items[0].product.currency or 'USD'

    profile = _customer_for(full_name, phone, email, address, city)

    try:
        with transaction.atomic():
            lines = [(i.product_id, i.variant_id, i.quantity) for i in items]
            product_ids = sorted({i.product_id for i in items})
            variant_ids = sorted({i.variant_id for i in items if i.variant_id})
            locked_products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=product_ids).order_by('pk')}
            locked_variants = {v.pk: v for v in ProductVariant.objects.select_for_update().filter(pk__in=variant_ids).order_by('pk')}

            short = []
            for item in items:
                row = locked_variants.get(item.variant_id) if item.variant_id else locked_products.get(item.product_id)
                available = row.stock_quantity if row else 0
                if available < item.quantity:
                    label = item.product.name + (f" ({item.variant.name})" if item.variant_id else '')
                    short.append(f"{label}: {available} left" if available else f"{label}: out of stock")
            if short:
                raise CheckoutError('Not enough stock: ' + '; '.join(short) + '.', status=409, code='insufficient_stock')

            coupon = None
            if cart.coupon_id:
                coupon = Coupon.objects.select_for_update().get(pk=cart.coupon_id)
                valid, message = coupon.is_valid()
                if not valid:
                    raise CheckoutError(f'Coupon no longer valid: {message} Remove it and try again.', code='coupon_invalid')
                from ..services import check_coupon_customer_limit
                allowed, limit_message = check_coupon_customer_limit(coupon, profile)
                if not allowed:
                    raise CheckoutError(limit_message, code='coupon_limit')

            totals = pricing.quote(items, coupon=coupon, method=method, zone=zone)

            order = Order.objects.create(
                customer=profile,
                name=f"Online Order for {full_name}",
                order_number=_order_number(),
                stage=Order.Stage.CLOSED_WON,
                payment_status=Order.PaymentStatus.PENDING,
                source=Order.Source.API,
                sales_channel=Order.SalesChannel.WEB_SHOP,
                amount=totals['total'],
                subtotal_amount=totals['subtotal'],
                discount_amount=totals['discount'],
                delivery_fee=totals['delivery_fee'],
                currency=currency,
                contact_name=full_name,
                contact_phone=phone,
                contact_email=email,
                delivery_method=method,
                delivery_zone=zone,
                pickup_location=pickup,
                delivery_address=address,
                delivery_city=city,
                delivery_notes=(data.get('notes') or '').strip(),
                preferred_delivery_time=(data.get('preferred_delivery_time') or '').strip(),
                checkout_idempotency_key=key,
                reservation_expires_at=new_hold_expiry(),
                assigned_agent=getattr(profile, 'assigned_agent', None) or None,
            )
            OrderItem.objects.bulk_create([
                OrderItem(
                    order=order,
                    product=item.product,
                    variant=item.variant if item.variant_id else None,
                    product_sku=item.product.sku,
                    product_description=(f"{item.product.name} — {item.variant.name}" if item.variant_id else None),
                    quantity=item.quantity,
                    unit_price=pricing.line_unit_price(item),
                    total_amount=pricing.line_unit_price(item) * item.quantity,
                )
                for item in items
            ])
            deduct_stock(lines)
            if coupon:
                Coupon.objects.filter(pk=coupon.pk).update(uses=F('uses') + 1)

            order.notes = _summary_note(order, items, pickup)
            order.save(update_fields=['notes'])

            cart.items.all().delete()
            cart.coupon = None
            cart.discount_amount = 0
            cart.save(update_fields=['coupon', 'discount_amount'])
    except IntegrityError:
        # Two identical submits raced past the lookup above; the unique key
        # let exactly one through. Return that one.
        existing = find_order_by_idempotency_key(key)
        if existing:
            return existing, False
        raise
    return order, True
