"""
Cart pricing shared by the cart API, the checkout quote and order placement,
so the total a customer sees is computed by exactly the code that charges them.
"""
from decimal import Decimal, ROUND_HALF_UP

from ..models import Coupon

ZERO = Decimal('0.00')


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def line_unit_price(item) -> Decimal:
    """Unit price for a cart line (variant override wins over product price)."""
    variant = getattr(item, 'variant', None)
    if variant is not None and variant.price_override is not None:
        return money(variant.price_override)
    return money(item.product.price)


def cart_subtotal(items) -> Decimal:
    return sum((line_unit_price(i) * i.quantity for i in items), ZERO)


def coupon_discount(coupon, items, subtotal: Decimal) -> Decimal:
    """
    Discount a coupon gives on these lines right now, re-validated against live
    state (the amount stored on the cart when it was applied can be stale).
    """
    if not coupon:
        return ZERO
    valid, _ = coupon.is_valid()
    if not valid or subtotal < coupon.minimum_order_amount:
        return ZERO
    product_ids = set(coupon.applicable_products.values_list('id', flat=True))
    category_ids = set(coupon.applicable_categories.values_list('id', flat=True))
    if product_ids or category_ids:
        eligible = sum(
            (line_unit_price(i) * i.quantity for i in items
             if i.product_id in product_ids or i.product.category_id in category_ids),
            ZERO,
        )
    else:
        eligible = subtotal
    if eligible <= 0:
        return ZERO
    return money(coupon.calculate_discount(eligible))


def delivery_fee(method: str, zone, discounted_subtotal: Decimal, coupon=None) -> Decimal:
    if method != 'delivery' or zone is None:
        return ZERO
    if coupon is not None and coupon.discount_type == Coupon.DiscountType.FREE_SHIPPING:
        valid, _ = coupon.is_valid()
        if valid and discounted_subtotal >= coupon.minimum_order_amount:
            return ZERO
    return money(zone.fee_for(discounted_subtotal))


def quote(items, coupon=None, method: str = 'delivery', zone=None) -> dict:
    subtotal = cart_subtotal(items)
    discount = min(coupon_discount(coupon, items, subtotal), subtotal)
    after_discount = subtotal - discount
    fee = delivery_fee(method, zone, after_discount, coupon)
    return {
        'subtotal': subtotal,
        'discount': discount,
        'delivery_fee': fee,
        'total': after_discount + fee,
    }
