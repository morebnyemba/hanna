"""
Public storefront API: /crm-api/shop/...

Catalogue reads are anonymous, cached and throttled per IP. Cart endpoints
work off the guest session (or the signed-in user). Orders are reachable only
with the signed token returned at checkout.
"""
import logging

from django.conf import settings
from django.db import transaction
from django.utils.crypto import constant_time_compare
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from ..models import CartItem, Coupon, DeliveryZone, PickupLocation, Product, ProductVariant
from ..sections import SECTION_COLLECTIONS, SHOP_SECTIONS
from . import cache as shop_cache
from . import pricing
from .cart import MAX_LINE_QUANTITY, cart_items, get_or_create_cart, represent_cart
from .catalog import CategoryTree, Listing, ListingParams, product_slug, public_products, suggest
from .checkout import CheckoutError, place_order, resolve_fulfilment
from .phone import InvalidPhone, normalize_phone
from .serializers import (
    DeliveryZoneSerializer, PickupLocationSerializer, ShopProductDetailSerializer,
    ShopProductListSerializer, order_summary,
)
from .tokens import make_order_token, token_matches

logger = logging.getLogger(__name__)


class ShopSearchThrottle(AnonRateThrottle):
    """
    Per-IP limit for catalogue reads. The Next.js server renders pages for
    every visitor from one IP, so it identifies itself with SHOP_SERVER_KEY
    and is exempt (it has its own data cache in front of us).
    """
    scope = 'shop_search'

    def allow_request(self, request, view):
        key = getattr(settings, 'SHOP_SERVER_KEY', '')
        if key and constant_time_compare(request.headers.get('X-Shop-Server-Key', ''), key):
            return True
        return super().allow_request(request, view)


class ShopCheckoutThrottle(AnonRateThrottle):
    scope = 'shop_checkout'


class ShopOrderStatusThrottle(AnonRateThrottle):
    scope = 'shop_order_status'


class ShopPaymentThrottle(AnonRateThrottle):
    scope = 'payment_initiation'


def _error(exc: CheckoutError):
    return Response(
        {'error': exc.message, 'code': exc.code, 'field_errors': exc.field_errors},
        status=exc.status,
    )


def _cached(namespace, raw_key, builder):
    key = shop_cache.make_key(namespace, raw_key)
    data = shop_cache.get(key)
    if data is None:
        data = builder()
        shop_cache.set(key, data)
    return data


# --- Catalogue -------------------------------------------------------------

@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopSearchThrottle])
def products(request):
    """
    GET /crm-api/shop/products/?section=&collection=&category=&q=&brand=a,b
        &min=&max=&in_stock=1&on_sale=1&sort=&page=&page_size=
    """
    params = ListingParams.from_query(request.query_params)

    def build():
        listing = Listing(params)
        rows, total, pages = listing.page()
        ctx = {'request': request, 'section_map': listing.tree.section_map}
        return {
            'count': total,
            'page': params.page,
            'pages': pages,
            'page_size': params.page_size,
            'sort': params.effective_sort,
            'results': ShopProductListSerializer(rows, many=True, context=ctx).data,
            'facets': listing.facets(),
        }

    return Response(_cached('list', params.cache_key(), build))


def _warranty_for(product, tree):
    from warranty.models import WarrantyRule
    category_chain = tree.ancestors(product.category_id) if product.category_id else []
    rule = (
        WarrantyRule.objects.filter(is_active=True)
        .filter(Q(product=product) | Q(product_category_id__in=category_chain))
        .order_by('-priority', '-created_at')
    )
    # A product-specific rule beats any category rule.
    specific = [r for r in rule if r.product_id == product.pk]
    chosen = specific[0] if specific else next(iter(rule), None)
    if not chosen:
        return None
    days = chosen.warranty_duration_days
    if days % 365 == 0:
        label = f"{days // 365}-year warranty" if days != 365 else '1-year warranty'
    elif days % 30 == 0:
        label = f"{days // 30}-month warranty"
    else:
        label = f"{days}-day warranty"
    return {'label': label, 'days': days, 'terms': chosen.terms_and_conditions or ''}


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopSearchThrottle])
def product_detail(request, pk):
    """GET /crm-api/shop/products/<id>/ : full product page data plus related items."""
    def build():
        product = (
            public_products().select_related('category')
            .prefetch_related('images', 'tags', 'reviews', 'variants', 'compatible_products')
            .filter(pk=pk).first()
        )
        if product is None:
            return {'_missing': True}
        tree = CategoryTree()
        ctx = {
            'request': request,
            'section_map': tree.section_map,
            'tree': tree,
            'warranty': _warranty_for(product, tree),
        }
        data = ShopProductDetailSerializer(product, context=ctx).data

        related_qs = public_products().exclude(pk=product.pk)
        if product.category_id:
            related_qs = related_qs.filter(category_id=product.category_id)
        else:
            related_qs = related_qs.none()
        related = list(
            related_qs.select_related('category').prefetch_related('images', 'tags', 'reviews', 'variants')
            .order_by('-featured', '-stock_quantity', 'name')[:8]
        )
        compatible = [c for c in product.compatible_products.all() if c.is_active and c.published][:8]
        data['related'] = ShopProductListSerializer(related, many=True, context=ctx).data
        data['compatible'] = ShopProductListSerializer(
            Product.objects.filter(pk__in=[c.pk for c in compatible]).select_related('category')
            .prefetch_related('images', 'tags', 'reviews', 'variants'),
            many=True, context=ctx,
        ).data
        return data

    data = _cached('detail', str(pk), build)
    if data.get('_missing'):
        return Response({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
    return Response(data)


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopSearchThrottle])
def search_suggest(request):
    """GET /crm-api/shop/suggest/?q=sam : typeahead products + categories."""
    q = request.query_params.get('q', '')

    def build():
        rows, categories = suggest(q)
        tree_map = CategoryTree().section_map if rows else {}
        return {
            'products': ShopProductListSerializer(rows, many=True, context={'request': request, 'section_map': tree_map}).data,
            'categories': categories,
        }

    return Response(_cached('suggest', q.strip().lower()[:100], build))


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopSearchThrottle])
def sections(request):
    """GET /crm-api/shop/sections/ : departments with product counts and sub-categories."""
    def build():
        tree = CategoryTree()
        out = []
        for key, spec in SHOP_SECTIONS.items():
            listing = Listing(ListingParams(section=key), tree)
            qs = listing.filtered()
            facets = listing.facets()
            out.append({
                'key': key,
                'name': spec['name'],
                'description': spec['description'],
                'count': qs.count(),
                'categories': facets['categories'][:12],
                'collections': [
                    {'key': ck, 'name': cv['name']} for ck, cv in SECTION_COLLECTIONS.get(key, {}).items()
                ],
            })
        return {'sections': out}

    return Response(_cached('sections', 'all', build))


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopSearchThrottle])
def home(request):
    """GET /crm-api/shop/home/ : merchandising data for the storefront home page."""
    from .home import build_home
    return Response(_cached('home', 'all', lambda: build_home(request)))


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopSearchThrottle])
def sitemap_entries(request):
    """GET /crm-api/shop/sitemap/ : every public product and category, for sitemap.xml."""
    def build():
        tree = CategoryTree()
        rows = public_products().only('id', 'name', 'updated_at', 'category_id').order_by('id')
        return {
            'products': [
                {'slug': product_slug(p), 'updated_at': p.updated_at.isoformat() if p.updated_at else None}
                for p in rows.iterator(chunk_size=500)
            ],
            'categories': [
                {'slug': tree.slug(cid), 'section': tree.section_map.get(cid)}
                for cid in tree.rows if tree.section_map.get(cid)
            ],
        }

    return Response(_cached('sitemap', 'all', build))


# --- Cart ------------------------------------------------------------------

def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
def cart_view(request):
    """GET /crm-api/shop/cart/"""
    return Response(represent_cart(get_or_create_cart(request), request))


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def cart_add(request):
    """POST /crm-api/shop/cart/items/ {product_id, variant_id?, quantity?} (adds to any existing line)"""
    product_id = _int(request.data.get('product_id'))
    variant_id = _int(request.data.get('variant_id'))
    quantity = _int(request.data.get('quantity'), 1)
    if not product_id or quantity is None or quantity < 1 or quantity > MAX_LINE_QUANTITY:
        return Response({'error': 'Choose a product and a quantity between 1 and 99.'}, status=status.HTTP_400_BAD_REQUEST)
    product = public_products().filter(pk=product_id).prefetch_related('variants').first()
    if product is None:
        return Response({'error': 'This product is no longer available.'}, status=status.HTTP_404_NOT_FOUND)
    active_variants = [v for v in product.variants.all() if v.is_active]
    variant = None
    if variant_id:
        variant = next((v for v in active_variants if v.pk == variant_id), None)
        if variant is None:
            return Response({'error': 'That option is no longer available.'}, status=status.HTTP_404_NOT_FOUND)
    elif active_variants:
        return Response({'error': 'Choose an option first.', 'code': 'variant_required'}, status=status.HTTP_400_BAD_REQUEST)
    price = variant.price_override if (variant and variant.price_override is not None) else product.price
    if not price:
        return Response({'error': 'This item has no online price. Ask us on WhatsApp.'}, status=status.HTTP_400_BAD_REQUEST)

    cart = get_or_create_cart(request)
    available = variant.stock_quantity if variant else product.stock_quantity
    with transaction.atomic():
        item = CartItem.objects.select_for_update().filter(cart=cart, product=product, variant=variant).first()
        new_qty = (item.quantity if item else 0) + quantity
        if available <= 0:
            return Response({'error': 'Sorry, this is out of stock.', 'code': 'out_of_stock'}, status=status.HTTP_409_CONFLICT)
        if new_qty > available:
            return Response(
                {'error': f'Only {available} available.', 'code': 'insufficient_stock', 'available': available},
                status=status.HTTP_409_CONFLICT,
            )
        if item:
            item.quantity = new_qty
            item.save(update_fields=['quantity', 'updated_at'])
        else:
            item = CartItem.objects.create(cart=cart, product=product, variant=variant, quantity=quantity)
    if cart.first_item_at is None:
        cart.first_item_at = timezone.now()
        cart.save(update_fields=['first_item_at', 'updated_at'])
    else:
        cart.save(update_fields=['updated_at'])
    return Response(represent_cart(cart, request), status=status.HTTP_200_OK)


@api_view(['PATCH', 'DELETE'])
@permission_classes([permissions.AllowAny])
def cart_item(request, item_id):
    """PATCH /crm-api/shop/cart/items/<id>/ {quantity} | DELETE to remove."""
    cart = get_or_create_cart(request)
    item = CartItem.objects.select_related('product', 'variant').filter(pk=item_id, cart=cart).first()
    if item is None:
        return Response({'error': 'That item is not in your cart.'}, status=status.HTTP_404_NOT_FOUND)
    if request.method == 'DELETE':
        item.delete()
    else:
        quantity = _int(request.data.get('quantity'))
        if quantity is None or quantity < 0 or quantity > MAX_LINE_QUANTITY:
            return Response({'error': 'Quantity must be between 0 and 99.'}, status=status.HTTP_400_BAD_REQUEST)
        if quantity == 0:
            item.delete()
        else:
            available = item.available_stock
            if quantity > available:
                return Response(
                    {'error': f'Only {available} available.', 'code': 'insufficient_stock', 'available': available},
                    status=status.HTTP_409_CONFLICT,
                )
            item.quantity = quantity
            item.save(update_fields=['quantity', 'updated_at'])
    cart.save(update_fields=['updated_at'])
    return Response(represent_cart(cart, request))


@api_view(['POST', 'DELETE'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopCheckoutThrottle])
def cart_coupon(request):
    """POST /crm-api/shop/cart/coupon/ {code} | DELETE to remove."""
    cart = get_or_create_cart(request)
    if request.method == 'DELETE':
        cart.coupon = None
        cart.discount_amount = 0
        cart.save(update_fields=['coupon', 'discount_amount', 'updated_at'])
        return Response(represent_cart(cart, request))
    code = (request.data.get('code') or '').strip()
    coupon = Coupon.objects.filter(code__iexact=code).first() if code else None
    if coupon is None:
        return Response({'error': 'That code is not valid.'}, status=status.HTTP_404_NOT_FOUND)
    valid, message = coupon.is_valid()
    if not valid:
        return Response({'error': message}, status=status.HTTP_400_BAD_REQUEST)
    items = cart_items(cart)
    subtotal = pricing.cart_subtotal(items)
    if subtotal < coupon.minimum_order_amount:
        return Response({'error': f'This code needs an order of at least {coupon.minimum_order_amount}.'}, status=status.HTTP_400_BAD_REQUEST)
    discount = pricing.coupon_discount(coupon, items, subtotal)
    if discount <= 0 and coupon.discount_type != Coupon.DiscountType.FREE_SHIPPING:
        return Response({'error': 'This code does not apply to the items in your cart.'}, status=status.HTTP_400_BAD_REQUEST)
    cart.coupon = coupon
    cart.discount_amount = discount
    cart.save(update_fields=['coupon', 'discount_amount', 'updated_at'])
    return Response(represent_cart(cart, request))


# --- Checkout --------------------------------------------------------------

@api_view(['GET'])
@permission_classes([permissions.AllowAny])
def checkout_options(request):
    """GET /crm-api/shop/checkout/options/ : delivery zones, collection points, hold time."""
    from .reservations import hold_minutes
    return Response({
        'delivery_zones': DeliveryZoneSerializer(DeliveryZone.objects.filter(is_active=True), many=True).data,
        'pickup_locations': PickupLocationSerializer(PickupLocation.objects.filter(is_active=True), many=True).data,
        'stock_hold_minutes': hold_minutes(),
        'payment_methods': [
            {'key': 'ecocash', 'name': 'EcoCash'},
            {'key': 'innbucks', 'name': 'InnBucks'},
            {'key': 'omari', 'name': "O'mari"},
            {'key': 'telecash', 'name': 'Telecash'},
        ],
    })


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def checkout_quote(request):
    """POST /crm-api/shop/checkout/quote/ {delivery_method, delivery_zone_id} : live totals."""
    cart = get_or_create_cart(request)
    items = cart_items(cart)
    method = request.data.get('delivery_method') or 'delivery'
    zone = None
    if method == 'delivery' and request.data.get('delivery_zone_id'):
        zone = DeliveryZone.objects.filter(is_active=True, pk=_int(request.data.get('delivery_zone_id'))).first()
    coupon = cart.coupon if cart.coupon_id else None
    totals = pricing.quote(items, coupon=coupon, method=method, zone=zone)
    return Response({k: str(v) for k, v in totals.items()} | {
        'currency': (items[0].product.currency if items else 'USD') or 'USD',
        'delivery_priced': method != 'delivery' or zone is not None,
    })


def _checkout_response(order, created):
    return Response({
        'success': True,
        'created': created,
        'order_number': order.order_number,
        'order_token': make_order_token(order.order_number),
        'amount': str(order.amount),
        'currency': order.currency,
        'order': order_summary(order),
    }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopCheckoutThrottle])
def checkout(request):
    """
    POST /crm-api/shop/checkout/   Header: Idempotency-Key: <uuid>
    Body: {full_name, phone, email?, delivery_method, delivery_zone_id?, pickup_location_id?,
           address?, city?, preferred_delivery_time?, notes?}
    """
    key = request.headers.get('Idempotency-Key') or request.data.get('idempotency_key')
    cart = get_or_create_cart(request)
    try:
        order, created = place_order(cart, request.data, idempotency_key=key)
    except CheckoutError as exc:
        return _error(exc)
    return _checkout_response(order, created)


def _order_for_token(order_number, token):
    from customer_data.models import Order
    if not token_matches(token, order_number):
        return None
    return (
        Order.objects.select_related('delivery_zone', 'pickup_location', 'customer')
        .filter(order_number=order_number, sales_channel=Order.SalesChannel.WEB_SHOP).first()
    )


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopOrderStatusThrottle])
def order_status(request, order_number):
    """GET /crm-api/shop/orders/<order_number>/?token=..."""
    token = request.query_params.get('token') or request.headers.get('X-Order-Token') or ''
    order = _order_for_token(order_number, token)
    if order is None:
        return Response({'error': 'This order link is invalid or has expired.'}, status=status.HTTP_404_NOT_FOUND)
    return Response(order_summary(order))


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopCheckoutThrottle])
def order_lookup(request):
    """
    POST /crm-api/shop/orders/lookup/ {order_number, contact}
    `contact` is the phone number or email used at checkout. Returns the
    order's access token so the customer can open their order page.
    Throttled and deliberately vague on failure to resist enumeration.
    """
    from customer_data.models import Order
    number = (request.data.get('order_number') or '').strip().upper()
    contact = (request.data.get('contact') or '').strip()
    not_found = Response(
        {'error': "We couldn't find an order with those details. Check the order number and the phone or email you used."},
        status=status.HTTP_404_NOT_FOUND,
    )
    if not number or not contact:
        return not_found
    order = Order.objects.filter(order_number__iexact=number, sales_channel=Order.SalesChannel.WEB_SHOP).first()
    if order is None:
        return not_found
    matched = False
    if '@' in contact:
        matched = bool(order.contact_email) and order.contact_email.lower() == contact.lower()
    else:
        try:
            matched = normalize_phone(contact) == order.contact_phone
        except InvalidPhone:
            matched = False
    if not matched:
        return not_found
    return Response({'order_number': order.order_number, 'order_token': make_order_token(order.order_number)})


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@throttle_classes([ShopPaymentThrottle])
def order_pay(request, order_number):
    """
    POST /crm-api/shop/orders/<order_number>/pay/ {token, method, phone, email?}
    Starts (or retries, with any wallet) payment for an unpaid order without
    creating a new order.
    """
    from customer_data.models import Order
    from paynow_integration.express import SUPPORTED_METHODS, start_express_payment
    from .reservations import extend_hold, try_rereserve

    order = _order_for_token(order_number, request.data.get('token') or '')
    if order is None:
        return Response({'error': 'This order link is invalid or has expired.'}, status=status.HTTP_404_NOT_FOUND)
    method = (request.data.get('method') or 'ecocash').lower()
    if method not in SUPPORTED_METHODS:
        return Response({'error': 'Choose a payment method.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        phone = normalize_phone(request.data.get('phone') or order.contact_phone)
    except InvalidPhone as exc:
        return Response({'error': str(exc), 'field_errors': {'phone': str(exc)}}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        locked = Order.objects.select_for_update().select_related('customer').get(pk=order.pk)
        if locked.payment_status == Order.PaymentStatus.PAID:
            return Response({'error': 'This order is already paid.', 'code': 'already_paid'}, status=status.HTTP_409_CONFLICT)
        if locked.stock_released_at and not try_rereserve(locked):
            return Response(
                {'error': 'This order expired and some items sold out. Please place a new order.', 'code': 'expired'},
                status=status.HTTP_409_CONFLICT,
            )
        extend_hold(locked)
        _, data, ok = start_express_payment(locked, phone_number=phone, method=method, email=request.data.get('email') or '')
    if not ok:
        return Response({'error': data.get('message') or 'Could not start the payment.'}, status=status.HTTP_502_BAD_GATEWAY)
    return Response(data)


# --- Staff -----------------------------------------------------------------

class DeliveryZoneAdminViewSet(viewsets.ModelViewSet):
    """Staff CRUD for delivery zones: /crm-api/shop/admin/delivery-zones/"""
    queryset = DeliveryZone.objects.all()
    serializer_class = DeliveryZoneSerializer
    permission_classes = [permissions.IsAdminUser]
    pagination_class = None


class PickupLocationAdminViewSet(viewsets.ModelViewSet):
    """Staff CRUD for collection points: /crm-api/shop/admin/pickup-locations/"""
    queryset = PickupLocation.objects.all()
    serializer_class = PickupLocationSerializer
    permission_classes = [permissions.IsAdminUser]
    pagination_class = None


@api_view(['GET'])
@permission_classes([permissions.IsAdminUser])
def funnel(request):
    """
    GET /crm-api/shop/admin/funnel/?days=30
    Web-shop funnel from first-party data: carts that got an item, orders
    placed, orders paid, expired holds and revenue, per day and in total.
    """
    from datetime import timedelta
    from django.db.models import Sum
    from django.db.models.functions import TruncDate
    from customer_data.models import Order
    from ..models import Cart

    days = max(1, min(365, _int(request.query_params.get('days'), 30)))
    since = timezone.now() - timedelta(days=days)

    carts = (
        Cart.objects.filter(first_item_at__gte=since)
        .annotate(day=TruncDate('first_item_at')).values('day').annotate(n=Count('id'))
    )
    orders = Order.objects.filter(sales_channel=Order.SalesChannel.WEB_SHOP, created_at__gte=since)
    placed = orders.annotate(day=TruncDate('created_at')).values('day').annotate(n=Count('id'))
    paid_qs = orders.filter(payment_status=Order.PaymentStatus.PAID)
    paid = paid_qs.annotate(day=TruncDate('created_at')).values('day').annotate(n=Count('id'), revenue=Sum('amount'))
    expired = orders.filter(stock_released_at__isnull=False).annotate(day=TruncDate('created_at')).values('day').annotate(n=Count('id'))

    series = {}
    for rows, field in ((carts, 'carts'), (placed, 'orders'), (expired, 'expired')):
        for r in rows:
            series.setdefault(r['day'].isoformat(), {})[field] = r['n']
    for r in paid:
        entry = series.setdefault(r['day'].isoformat(), {})
        entry['paid'] = r['n']
        entry['revenue'] = str(r['revenue'] or 0)
    daily = [
        {'date': d, 'carts': v.get('carts', 0), 'orders': v.get('orders', 0), 'paid': v.get('paid', 0),
         'expired': v.get('expired', 0), 'revenue': v.get('revenue', '0')}
        for d, v in sorted(series.items())
    ]
    totals = {
        'carts': sum(d['carts'] for d in daily),
        'orders': orders.count(),
        'paid': paid_qs.count(),
        'expired': orders.filter(stock_released_at__isnull=False).count(),
        'revenue': str(paid_qs.aggregate(s=Sum('amount'))['s'] or 0),
        'needs_attention': orders.exclude(attention_reason='').count(),
    }
    totals['cart_to_order'] = round(totals['orders'] / totals['carts'] * 100, 1) if totals['carts'] else None
    totals['order_to_paid'] = round(totals['paid'] / totals['orders'] * 100, 1) if totals['orders'] else None
    return Response({'days': days, 'totals': totals, 'daily': daily})
