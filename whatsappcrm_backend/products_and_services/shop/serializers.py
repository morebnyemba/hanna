"""
Public storefront representations. Every field is listed explicitly: nothing
internal (Meta sync state, Zoho IDs, supplier codes, exact stock counts) can
leak just because someone added a model field.
"""
from decimal import Decimal

from django.conf import settings
from django.utils.text import Truncator
from rest_framework import serializers

from ..models import DeliveryZone, PickupLocation
from .catalog import LOW_STOCK_THRESHOLD, product_slug


def media_url(file_field, request=None):
    if not file_field:
        return None
    try:
        url = file_field.url
    except ValueError:
        return None
    if url.startswith('http://') or url.startswith('https://'):
        return url
    base = getattr(settings, 'SHOP_MEDIA_BASE_URL', '')
    if base:
        return base.rstrip('/') + url
    return request.build_absolute_uri(url) if request else url


def stock_status(qty: int) -> str:
    if qty <= 0:
        return 'out_of_stock'
    if qty <= LOW_STOCK_THRESHOLD:
        return 'low_stock'
    return 'in_stock'


def _approved(product):
    return [r for r in product.reviews.all() if r.is_approved]


def _discount_percent(price, compare_at):
    if price and compare_at and compare_at > price:
        return int(round((1 - Decimal(price) / Decimal(compare_at)) * 100))
    return None


def _summary(product, length=140):
    text = product.short_description or product.description or ''
    return Truncator(' '.join(text.split())).chars(length)


class ShopProductListSerializer(serializers.BaseSerializer):
    """Lean card representation for listings, search and carousels."""

    def to_representation(self, p):
        request = self.context.get('request')
        section_map = self.context.get('section_map') or {}
        images = list(p.images.all())
        reviews = _approved(p)
        active_variants = [v for v in p.variants.all() if v.is_active]
        qty = p.stock_quantity
        if active_variants:
            qty = sum(v.stock_quantity for v in active_variants)
        status = stock_status(qty)
        return {
            'id': p.pk,
            'slug': product_slug(p),
            'name': p.name,
            'brand': p.brand or '',
            'sku': p.sku or '',
            'summary': _summary(p),
            'price': str(p.price) if p.price is not None else None,
            'compare_at_price': str(p.compare_at_price) if p.compare_at_price and p.price and p.compare_at_price > p.price else None,
            'discount_percent': _discount_percent(p.price, p.compare_at_price),
            'currency': p.currency or 'USD',
            'stock_status': status,
            'stock_left': qty if status == 'low_stock' else None,
            'section': section_map.get(p.category_id) if p.category_id else None,
            'category': {'id': p.category_id, 'name': p.category.name} if p.category_id else None,
            'image': ({'url': media_url(images[0].image, request), 'alt': images[0].alt_text or p.name} if images else None),
            'tags': [{'name': t.name, 'slug': t.slug, 'color': t.color} for t in p.tags.all()],
            'rating': round(sum(r.rating for r in reviews) / len(reviews), 1) if reviews else None,
            'review_count': len(reviews),
            'has_variants': bool(active_variants),
            'featured': p.featured,
            'product_type': p.product_type,
        }


class ShopProductDetailSerializer(ShopProductListSerializer):
    def to_representation(self, p):
        data = super().to_representation(p)
        request = self.context.get('request')
        tree = self.context.get('tree')
        data['description'] = p.description or ''
        data['images'] = [
            {'url': media_url(img.image, request), 'alt': img.alt_text or p.name}
            for img in p.images.all()
        ]
        data['variants'] = [
            {
                'id': v.pk,
                'name': v.name,
                'attributes': v.attributes or {},
                'price': str(v.price_override if v.price_override is not None else p.price) if (v.price_override is not None or p.price is not None) else None,
                'stock_status': stock_status(v.stock_quantity),
                'stock_left': v.stock_quantity if stock_status(v.stock_quantity) == 'low_stock' else None,
                'image': media_url(v.image, request),
            }
            for v in p.variants.all() if v.is_active
        ]
        specs = []
        if p.brand:
            specs.append({'label': 'Brand', 'value': p.brand})
        if p.sku:
            specs.append({'label': 'SKU', 'value': p.sku})
        if p.weight_kg:
            specs.append({'label': 'Weight', 'value': f"{p.weight_kg.normalize()} kg"})
        dims = p.dimensions or {}
        if isinstance(dims, dict) and all(dims.get(k) for k in ('length', 'width', 'height')):
            specs.append({'label': 'Dimensions (L × W × H)', 'value': f"{dims['length']} × {dims['width']} × {dims['height']} cm"})
        if p.country_of_origin:
            specs.append({'label': 'Country of origin', 'value': p.country_of_origin})
        data['specs'] = specs
        data['breadcrumbs'] = tree.breadcrumbs(p.category_id) if (tree and p.category_id) else []
        data['warranty'] = self.context.get('warranty')
        data['reviews'] = [
            {'name': r.reviewer_name, 'rating': r.rating, 'comment': r.comment,
             'verified': bool(getattr(r, 'verified_purchase', False)), 'date': r.created_at.date().isoformat()}
            for r in sorted(_approved(p), key=lambda r: r.created_at, reverse=True)[:20]
        ]
        data['updated_at'] = p.updated_at.isoformat() if p.updated_at else None
        return data


class DeliveryZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryZone
        fields = ['id', 'name', 'description', 'fee', 'free_over', 'estimated_days', 'is_active', 'sort_order']


class PickupLocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PickupLocation
        fields = ['id', 'name', 'address', 'opening_hours', 'phone', 'is_active', 'sort_order']


def order_summary(order, *, include_private=True):
    """Customer-facing order view (requires the order token to reach)."""
    from customer_data.models import Order
    latest = order.payments.order_by('-created_at').first() if hasattr(order, 'payments') else None
    items = [
        {
            'name': (i.product_description or (i.product.name if i.product else i.product_sku) or 'Item'),
            'sku': i.product_sku or (i.product.sku if i.product else ''),
            'quantity': i.quantity,
            'unit_price': str(i.unit_price),
            'total': str(i.total_amount),
            'product_id': i.product_id,
        }
        for i in order.items.select_related('product')
    ]
    if order.payment_status == Order.PaymentStatus.PAID:
        state = 'dispatched' if order.dispatch_date else 'paid'
    elif order.stock_released_at:
        state = 'expired'
    else:
        state = 'awaiting_payment'
    data = {
        'order_number': order.order_number,
        'state': state,
        'payment_status': order.payment_status,
        'created_at': order.created_at.isoformat(),
        'reservation_expires_at': order.reservation_expires_at.isoformat() if order.reservation_expires_at else None,
        'currency': order.currency,
        'subtotal': str(order.subtotal_amount if order.subtotal_amount is not None else order.amount),
        'discount': str(order.discount_amount or 0),
        'delivery_fee': str(order.delivery_fee or 0),
        'total': str(order.amount),
        'items': items,
        'delivery_method': order.delivery_method,
        'delivery_zone': order.delivery_zone.name if order.delivery_zone_id else None,
        'delivery_estimate': order.delivery_zone.estimated_days if order.delivery_zone_id else None,
        'pickup_location': (
            {'name': order.pickup_location.name, 'address': order.pickup_location.address,
             'opening_hours': order.pickup_location.opening_hours}
            if order.pickup_location_id else None
        ),
        'dispatch_date': order.dispatch_date.isoformat() if order.dispatch_date else None,
        'tracking_number': order.tracking_number or None,
        'latest_payment': (
            {'reference': latest.provider_transaction_id, 'status': latest.status, 'method': latest.payment_method}
            if latest else None
        ),
    }
    if include_private:
        data.update({
            'contact_name': order.contact_name,
            'contact_phone': order.contact_phone,
            'contact_email': order.contact_email,
            'delivery_address': order.delivery_address,
            'delivery_city': order.delivery_city,
            'preferred_delivery_time': order.preferred_delivery_time,
        })
    return data
