"""Lean, variant-aware cart representation and lookup for the storefront."""
from ..models import Cart
from . import pricing
from .catalog import product_slug
from .serializers import media_url, stock_status

MAX_LINE_QUANTITY = 99


def get_or_create_cart(request):
    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        return cart
    if not request.session.session_key:
        request.session.create()
    cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
    return cart


def cart_items(cart):
    return list(
        cart.items.select_related('product', 'product__category', 'variant')
        .prefetch_related('product__images').order_by('created_at', 'pk')
    )


def line_issue(item):
    p = item.product
    if not (p.is_active and p.published):
        return 'This item is no longer available.'
    if item.variant_id and not item.variant.is_active:
        return 'This option is no longer available.'
    if pricing.line_unit_price(item) <= 0:
        return 'No online price. Ask us on WhatsApp.'
    available = item.available_stock
    if available <= 0:
        return 'Out of stock.'
    if item.quantity > available:
        return f'Only {available} left. Reduce the quantity to continue.'
    return None


def represent_cart(cart, request=None):
    items = cart_items(cart)
    coupon = cart.coupon if cart.coupon_id else None
    totals = pricing.quote(items, coupon=coupon, method='collection')
    lines = []
    for item in items:
        p = item.product
        images = list(p.images.all())
        image = media_url(item.variant.image, request) if item.variant_id and item.variant.image else (
            media_url(images[0].image, request) if images else None
        )
        unit = pricing.line_unit_price(item)
        available = item.available_stock
        lines.append({
            'id': item.pk,
            'product_id': p.pk,
            'variant_id': item.variant_id,
            'slug': product_slug(p),
            'name': p.name,
            'variant_name': item.variant.name if item.variant_id else None,
            'sku': p.sku or '',
            'image': image,
            'unit_price': str(unit),
            'quantity': item.quantity,
            'line_total': str(unit * item.quantity),
            'stock_status': stock_status(available),
            'max_quantity': max(0, min(available, MAX_LINE_QUANTITY)),
            'issue': line_issue(item),
            'category': p.category.name if p.category_id else None,
            'brand': p.brand or '',
        })
    return {
        'id': cart.pk,
        'items': lines,
        'item_count': sum(i.quantity for i in items),
        'currency': (items[0].product.currency if items else 'USD') or 'USD',
        'subtotal': str(totals['subtotal']),
        'discount': str(totals['discount']),
        'total': str(totals['subtotal'] - totals['discount']),
        'coupon': {'code': coupon.code, 'description': coupon.description} if coupon else None,
        'can_checkout': bool(lines) and not any(l['issue'] for l in lines),
    }
