"""
Tests for the online shop: stock holds and release, order tokens, idempotent
checkout, delivery pricing, the public catalogue API and the cart API.
"""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from customer_data.models import Order, Payment, PaymentStatus
from warranty.models import WarrantyRule
from .models import (
    Coupon, DeliveryZone, PickupLocation, Product, ProductCategory, ProductImage,
    ProductVariant,
)
from .shop.phone import InvalidPhone, normalize_phone
from .shop.reservations import mark_order_paid, release_expired_reservations
from .shop.tokens import make_order_token, order_number_from_token

User = get_user_model()
META = patch('meta_integration.catalog_service.MetaCatalogService')


def make_product(name, category=None, price='100.00', stock=10, **kw):
    kw.setdefault('product_type', 'hardware')
    kw.setdefault('is_active', True)
    kw.setdefault('published', True)
    return Product.objects.create(
        name=name, category=category, price=Decimal(price), stock_quantity=stock, **kw,
    )


CUSTOMER = {
    'full_name': 'Tendai Moyo',
    'phone': '0771 234 567',
    'email': '',
    'delivery_method': 'delivery',
    'address': '12 Samora Machel Ave',
    'city': 'Harare',
}


class ShopTestCase(TestCase):
    def setUp(self):
        self.meta = META.start()
        self.addCleanup(META.stop)
        for alias in ('default', 'shop'):
            caches[alias].clear()
        self.client = APIClient()

    def add(self, product, quantity=1, variant=None):
        body = {'product_id': product.pk, 'quantity': quantity}
        if variant:
            body['variant_id'] = variant.pk
        return self.client.post('/crm-api/shop/cart/items/', body, format='json')

    def checkout(self, data=None, key=None, **extra):
        headers = {'HTTP_IDEMPOTENCY_KEY': key} if key else {}
        return self.client.post('/crm-api/shop/checkout/', data or CUSTOMER, format='json', **headers, **extra)


# --- units -------------------------------------------------------------------

class PhoneAndTokenTests(TestCase):
    def test_zimbabwe_formats_normalise(self):
        for raw in ('0771234567', '0771 234 567', '771234567', '+263 77 123 4567', '263771234567', '00263771234567'):
            self.assertEqual(normalize_phone(raw), '263771234567', raw)

    def test_international_numbers_keep_their_country(self):
        self.assertEqual(normalize_phone('+27 82 123 4567'), '27821234567')

    def test_bad_numbers_rejected(self):
        for raw in ('', '12', '+263 77 123', 'abc'):
            with self.assertRaises(InvalidPhone):
                normalize_phone(raw)

    def test_token_roundtrip_and_tamper(self):
        token = make_order_token('WA-ABC123')
        self.assertEqual(order_number_from_token(token), 'WA-ABC123')
        self.assertIsNone(order_number_from_token(token[:-2] + 'xx'))
        self.assertIsNone(order_number_from_token('WA-ABC123'))


# --- Phase 0: holds, tokens, idempotency -------------------------------------

class StockHoldTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.product = make_product('Inverter 5kVA', stock=3)

    def place(self, qty=2):
        self.add(self.product, qty)
        res = self.checkout()
        self.assertEqual(res.status_code, 201, res.data)
        return Order.objects.get(order_number=res.data['order_number']), res.data

    def test_checkout_holds_stock_and_sets_expiry(self):
        order, data = self.place()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 1)
        self.assertIsNotNone(order.reservation_expires_at)
        self.assertEqual(order.sales_channel, Order.SalesChannel.WEB_SHOP)
        self.assertEqual(order.contact_phone, '263771234567')
        self.assertTrue(data['order_token'])

    def test_expired_unpaid_order_is_cancelled_and_restocked(self):
        order, _ = self.place()
        Order.objects.filter(pk=order.pk).update(reservation_expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(release_expired_reservations(), 1)
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)
        self.assertEqual(order.stage, Order.Stage.CLOSED_LOST)
        self.assertIsNotNone(order.stock_released_at)
        self.assertIsNone(order.reservation_expires_at)
        # Running again is a no-op (no double restock).
        self.assertEqual(release_expired_reservations(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)

    def test_unexpired_paid_or_cleared_orders_are_left_alone(self):
        fresh, _ = self.place(1)
        paid, _ = self.place(1)
        Order.objects.filter(pk=paid.pk).update(
            reservation_expires_at=timezone.now() - timedelta(minutes=1),
            payment_status=Order.PaymentStatus.PAID,
        )
        self.product.stock_quantity = 0
        self.product.save()
        self.assertEqual(release_expired_reservations(), 0)
        cleared = Order.objects.get(pk=fresh.pk)
        Order.objects.filter(pk=cleared.pk).update(reservation_expires_at=timezone.now() - timedelta(minutes=1))
        Payment.objects.create(order=cleared, amount=cleared.amount, status=PaymentStatus.SUCCESSFUL,
                               provider_transaction_id='PAY-X')
        self.assertEqual(release_expired_reservations(), 0)

    def test_paid_after_release_retakes_stock_or_flags(self):
        order, _ = self.place(2)
        Order.objects.filter(pk=order.pk).update(reservation_expires_at=timezone.now() - timedelta(minutes=1))
        release_expired_reservations()
        order = mark_order_paid(Order.objects.get(pk=order.pk))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 1)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertIsNone(order.stock_released_at)
        self.assertEqual(order.attention_reason, '')

        order2, _ = self.place(1)
        Order.objects.filter(pk=order2.pk).update(reservation_expires_at=timezone.now() - timedelta(minutes=1))
        release_expired_reservations()
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=0)
        order2 = mark_order_paid(Order.objects.get(pk=order2.pk))
        self.assertIn('Fulfil manually or refund', order2.attention_reason)

    def test_idempotent_checkout_creates_one_order(self):
        self.add(self.product, 1)
        first = self.checkout(key='key-123')
        self.assertEqual(first.status_code, 201)
        second = self.checkout(key='key-123')
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.data['created'])
        self.assertEqual(first.data['order_number'], second.data['order_number'])
        self.assertEqual(Order.objects.filter(sales_channel='web_shop').count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 2)


class OrderTokenTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.add(make_product('Battery 200Ah', stock=5))
        res = self.checkout()
        self.number, self.token = res.data['order_number'], res.data['order_token']

    def test_order_status_requires_token(self):
        url = f'/crm-api/shop/orders/{self.number}/'
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(url, {'token': 'nope'}).status_code, 404)
        other = make_order_token('WA-OTHER')
        self.assertEqual(self.client.get(url, {'token': other}).status_code, 404)
        res = self.client.get(url, {'token': self.token})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['state'], 'awaiting_payment')

    @patch('paynow_integration.express.PaynowService')
    def test_legacy_initiate_requires_token_for_web_orders(self, service):
        service.return_value.initiate_express_checkout_payment.return_value = {
            'success': True, 'poll_url': '', 'instructions': 'Approve on phone',
        }
        body = {'order_number': self.number, 'phone_number': '263771234567', 'payment_method': 'ecocash'}
        res = self.client.post('/crm-api/paynow/initiate-payment/', body, format='json')
        self.assertEqual(res.status_code, 403)
        res = self.client.post('/crm-api/paynow/initiate-payment/', {**body, 'order_token': self.token}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        # Amount always comes from the order.
        kwargs = service.return_value.initiate_express_checkout_payment.call_args.kwargs
        self.assertEqual(kwargs['amount'], Order.objects.get(order_number=self.number).amount)

    @patch('paynow_integration.express.PaynowService')
    def test_pay_endpoint_retries_without_new_order(self, service):
        service.return_value.initiate_express_checkout_payment.return_value = {'success': True, 'poll_url': ''}
        url = f'/crm-api/shop/orders/{self.number}/pay/'
        self.assertEqual(self.client.post(url, {'token': 'bad', 'method': 'ecocash'}, format='json').status_code, 404)
        for method in ('ecocash', 'innbucks'):
            res = self.client.post(url, {'token': self.token, 'method': method}, format='json')
            self.assertEqual(res.status_code, 200, res.data)
        order = Order.objects.get(order_number=self.number)
        self.assertEqual(order.payments.count(), 2)
        self.assertEqual(Order.objects.filter(sales_channel='web_shop').count(), 1)
        Order.objects.filter(pk=order.pk).update(payment_status=Order.PaymentStatus.PAID)
        res = self.client.post(url, {'token': self.token, 'method': 'ecocash'}, format='json')
        self.assertEqual(res.status_code, 409)

    def test_anonymous_legacy_product_api_hides_internal_fields(self):
        res = self.client.get('/crm-api/products/products/')
        self.assertEqual(res.status_code, 200)
        row = res.data['results'][0]
        for field in ('meta_sync_last_error', 'zoho_item_id', 'whatsapp_catalog_id', 'supplier_sku'):
            self.assertNotIn(field, row)
        self.assertIn('name', row)


# --- Phase 3: checkout rules ---------------------------------------------------

class CheckoutRuleTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.product = make_product('Fridge 300L', price='400.00', stock=4)
        self.zone = DeliveryZone.objects.create(name='Harare', fee=Decimal('10.00'), free_over=Decimal('1000.00'))
        self.pickup = PickupLocation.objects.create(name='Harare Store', address='1 Main St')

    def test_zone_required_when_zones_exist(self):
        self.add(self.product)
        res = self.checkout()
        self.assertEqual(res.status_code, 400)
        self.assertIn('delivery_zone_id', res.data['field_errors'])

    def test_delivery_fee_added_and_free_over_threshold(self):
        self.add(self.product)
        res = self.checkout({**CUSTOMER, 'delivery_zone_id': self.zone.pk})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(Decimal(res.data['amount']), Decimal('410.00'))
        self.assertEqual(res.data['order']['delivery_fee'], '10.00')

        self.add(self.product, 3)
        res = self.checkout({**CUSTOMER, 'delivery_zone_id': self.zone.pk})
        self.assertEqual(Decimal(res.data['amount']), Decimal('1200.00'))

    def test_free_shipping_coupon_zeroes_fee(self):
        Coupon.objects.create(code='SHIPFREE', discount_type='free_shipping')
        self.add(self.product)
        self.assertEqual(self.client.post('/crm-api/shop/cart/coupon/', {'code': 'shipfree'}, format='json').status_code, 200)
        quote = self.client.post('/crm-api/shop/checkout/quote/', {'delivery_method': 'delivery', 'delivery_zone_id': self.zone.pk}, format='json')
        self.assertEqual(quote.data['delivery_fee'], '0.00')
        res = self.checkout({**CUSTOMER, 'delivery_zone_id': self.zone.pk})
        self.assertEqual(Decimal(res.data['amount']), Decimal('400.00'))

    def test_collection_needs_no_address_and_is_free(self):
        self.add(self.product)
        res = self.checkout({'full_name': 'Rudo', 'phone': '+263712345678', 'delivery_method': 'collection',
                             'pickup_location_id': self.pickup.pk})
        self.assertEqual(res.status_code, 201, res.data)
        order = Order.objects.get(order_number=res.data['order_number'])
        self.assertEqual(order.delivery_method, 'collection')
        self.assertEqual(order.pickup_location, self.pickup)
        self.assertEqual(order.amount, Decimal('400.00'))
        self.assertEqual(order.contact_email, '')

    def test_invalid_phone_and_name_are_field_errors(self):
        self.add(self.product)
        res = self.checkout({**CUSTOMER, 'phone': '123', 'delivery_zone_id': self.zone.pk})
        self.assertEqual(res.status_code, 400)
        self.assertIn('phone', res.data['field_errors'])

    def test_unpublished_or_short_stock_blocks_checkout(self):
        self.add(self.product, 2)
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=1)
        res = self.checkout({**CUSTOMER, 'delivery_zone_id': self.zone.pk})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data['code'], 'insufficient_stock')
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=5, published=False)
        res = self.checkout({**CUSTOMER, 'delivery_zone_id': self.zone.pk})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data['code'], 'unavailable')

    def test_variant_price_and_stock(self):
        phone = make_product('Galaxy A15', price='150.00', stock=10)
        big = ProductVariant.objects.create(product=phone, name='256GB', price_override=Decimal('190.00'), stock_quantity=2)
        self.assertEqual(self.add(phone).data['code'], 'variant_required')
        self.assertEqual(self.add(phone, 3, variant=big).status_code, 409)
        cart = self.add(phone, 2, variant=big).data
        self.assertEqual(cart['subtotal'], '380.00')
        self.assertEqual(cart['items'][0]['variant_name'], '256GB')
        res = self.checkout({**CUSTOMER, 'delivery_zone_id': self.zone.pk})
        self.assertEqual(res.status_code, 201, res.data)
        big.refresh_from_db()
        self.assertEqual(big.stock_quantity, 0)
        item = Order.objects.get(order_number=res.data['order_number']).items.get()
        self.assertEqual(item.variant, big)
        self.assertEqual(item.unit_price, Decimal('190.00'))

    def test_legacy_checkout_still_works_and_returns_token(self):
        self.client.post('/crm-api/products/cart/add/', {'product_id': self.product.pk, 'quantity': 1}, format='json')
        res = self.client.post('/crm-api/products/cart/checkout/', {
            'full_name': 'Legacy User', 'email': 'l@example.com', 'phone': '0772000000', 'address': 'Somewhere',
        }, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data['order_token'])
        order = Order.objects.get(order_number=res.data['order_number'])
        self.assertEqual(order.delivery_fee, Decimal('0'))
        self.assertIn('to be confirmed', order.notes)


class CartApiTests(ShopTestCase):
    def test_add_update_remove_and_limits(self):
        product = make_product('Kettle', price='25.00', stock=3)
        cart = self.add(product, 2).data
        self.assertEqual(cart['item_count'], 2)
        self.assertEqual(self.add(product, 2).status_code, 409)
        item_id = cart['items'][0]['id']
        res = self.client.patch(f'/crm-api/shop/cart/items/{item_id}/', {'quantity': 3}, format='json')
        self.assertEqual(res.data['subtotal'], '75.00')
        self.assertEqual(self.client.patch(f'/crm-api/shop/cart/items/{item_id}/', {'quantity': 4}, format='json').status_code, 409)
        res = self.client.delete(f'/crm-api/shop/cart/items/{item_id}/')
        self.assertEqual(res.data['item_count'], 0)

    def test_cart_flags_items_that_became_unavailable(self):
        product = make_product('Blender', price='30.00', stock=2)
        self.add(product, 2)
        Product.objects.filter(pk=product.pk).update(stock_quantity=1)
        cart = self.client.get('/crm-api/shop/cart/').data
        self.assertFalse(cart['can_checkout'])
        self.assertIn('Only 1 left', cart['items'][0]['issue'])

    def test_cannot_add_unpublished_or_unpriced(self):
        hidden = make_product('Hidden', published=False)
        self.assertEqual(self.add(hidden).status_code, 404)
        unpriced = make_product('Quote only', price='0.00')
        self.assertEqual(self.add(unpriced).status_code, 400)


# --- Phase 1: catalogue API ------------------------------------------------------

class CatalogApiTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.phones = ProductCategory.objects.create(name='Phones')
        self.smart = ProductCategory.objects.create(name='Smartphones', parent=self.phones)
        self.appliances = ProductCategory.objects.create(name='Appliances')
        self.fridges = ProductCategory.objects.create(name='Fridges', parent=self.appliances)
        self.a15 = make_product('Samsung Galaxy A15', self.smart, price='150.00', brand='Samsung', featured=True)
        self.redmi = make_product('Redmi Note 13', self.smart, price='180.00', brand='Xiaomi', stock=0)
        self.loose = make_product('Tecno Spark phone', None, price='90.00', brand='Tecno')  # keyword fallback
        self.headphones = make_product('Sony headphones', None, price='60.00', brand='Sony')
        self.fridge = make_product('LG Fridge', self.fridges, price='500.00', brand='LG',
                                   compare_at_price=Decimal('600.00'))

    def get(self, **params):
        res = self.client.get('/crm-api/shop/products/', params)
        self.assertEqual(res.status_code, 200)
        return res.data

    def names(self, data):
        return [r['name'] for r in data['results']]

    def test_section_includes_assigned_and_keyword_matches(self):
        data = self.get(section='phones')
        self.assertCountEqual(self.names(data), ['Samsung Galaxy A15', 'Redmi Note 13', 'Tecno Spark phone'])
        self.assertNotIn('Sony headphones', self.names(data))
        # In-stock items come first in the default order.
        self.assertEqual(self.names(data)[-1], 'Redmi Note 13')

    def test_search_ranks_name_matches_first(self):
        data = self.get(q='galaxy')
        self.assertEqual(self.names(data)[0], 'Samsung Galaxy A15')
        self.assertEqual(self.get(q='zzzz-none')['count'], 0)

    def test_disjunctive_brand_facet_and_filters(self):
        data = self.get(section='phones', brand='Samsung')
        self.assertEqual(self.names(data), ['Samsung Galaxy A15'])
        brands = {b['name']: b['count'] for b in data['facets']['brands']}
        self.assertEqual(brands, {'Samsung': 1, 'Xiaomi': 1, 'Tecno': 1})
        self.assertEqual(self.get(section='phones', in_stock='1')['count'], 2)
        self.assertEqual(self.names(self.get(section='phones', min='100', max='160')), ['Samsung Galaxy A15'])
        self.assertEqual(self.names(self.get(on_sale='1')), ['LG Fridge'])

    def test_category_slug_includes_descendants_and_facet_rollup(self):
        data = self.get(category='phones')
        self.assertCountEqual(self.names(data), ['Samsung Galaxy A15', 'Redmi Note 13'])
        cats = self.get(section='appliances')['facets']['categories']
        self.assertEqual(cats, [{'slug': 'fridges', 'name': 'Fridges', 'count': 1}])

    def test_sorting_and_pagination(self):
        data = self.get(sort='price_asc', page_size=2)
        self.assertEqual(self.names(data), ['Sony headphones', 'Tecno Spark phone'])
        self.assertEqual(data['pages'], 3)
        self.assertEqual(self.get(sort='price_desc', page_size=1)['results'][0]['name'], 'LG Fridge')

    def test_card_payload_is_public_and_marks_stock(self):
        row = next(r for r in self.get(q='redmi')['results'])
        self.assertEqual(row['stock_status'], 'out_of_stock')
        self.assertEqual(row['slug'], f'{self.redmi.pk}-redmi-note-13')
        self.assertEqual(row['section'], 'phones')
        for internal in ('stock_quantity', 'meta_sync_last_error', 'zoho_item_id'):
            self.assertNotIn(internal, row)
        fridge = self.get(q='fridge')['results'][0]
        self.assertEqual(fridge['discount_percent'], 17)

    def test_detail_with_variants_warranty_related(self):
        ProductVariant.objects.create(product=self.a15, name='128GB', stock_quantity=3)
        WarrantyRule.objects.create(name='Phones 1y', product_category=self.phones, warranty_duration_days=365)
        res = self.client.get(f'/crm-api/shop/products/{self.a15.pk}/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['variants'][0]['stock_status'], 'low_stock')
        self.assertEqual(res.data['warranty']['label'], '1-year warranty')
        self.assertEqual([b['name'] for b in res.data['breadcrumbs']], ['Phones', 'Smartphones'])
        self.assertEqual([r['name'] for r in res.data['related']], ['Redmi Note 13'])
        Product.objects.filter(pk=self.redmi.pk).update(published=False)
        self.assertEqual(self.client.get(f'/crm-api/shop/products/{self.redmi.pk}/').status_code, 404)

    def test_listing_cache_is_invalidated_by_product_save(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.get(section='appliances')['count'], 1)
            make_product('Samsung Microwave', self.appliances, price='80.00')
        self.assertEqual(self.get(section='appliances')['count'], 2)

    def test_suggest_sections_and_sitemap(self):
        res = self.client.get('/crm-api/shop/suggest/', {'q': 'sam'})
        self.assertEqual(res.data['products'][0]['name'], 'Samsung Galaxy A15')
        sections = {s['key']: s for s in self.client.get('/crm-api/shop/sections/').data['sections']}
        self.assertEqual(sections['phones']['count'], 3)
        self.assertEqual(sections['furniture']['collections'][0]['key'], 'fitted')
        sitemap = self.client.get('/crm-api/shop/sitemap/').data
        self.assertEqual(len(sitemap['products']), 5)

    @override_settings(SHOP_MEDIA_BASE_URL='https://cdn.example.com')
    def test_image_urls_use_public_media_base(self):
        ProductImage.objects.create(product=self.a15, image='product_images/a15.jpg', alt_text='Front')
        row = self.get(q='galaxy')['results'][0]
        self.assertEqual(row['image'], {'url': 'https://cdn.example.com/media/product_images/a15.jpg', 'alt': 'Front'})


class FunnelTests(ShopTestCase):
    def test_staff_only_and_counts(self):
        self.assertIn(self.client.get('/crm-api/shop/admin/funnel/').status_code, (401, 403))
        self.add(make_product('Fan', stock=5))
        self.checkout()
        staff = User.objects.create_user('staff', password='x', is_staff=True)
        self.client.force_authenticate(staff)
        res = self.client.get('/crm-api/shop/admin/funnel/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['totals']['orders'], 1)
        self.assertEqual(res.data['totals']['carts'], 1)


class ConversionsTests(ShopTestCase):
    @override_settings(META_PIXEL_ID='123', META_CAPI_ACCESS_TOKEN='tok')
    def test_purchase_event_queued_on_payment_with_hashed_user_data(self):
        from .shop.conversions import purchase_payload
        self.add(make_product('Solar panel 450W', stock=5))
        number = self.checkout().data['order_number']
        order = Order.objects.get(order_number=number)
        with patch('products_and_services.tasks.send_shop_purchase_event.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                mark_order_paid(order)
        delay.assert_called_once_with(str(order.pk))
        payload = purchase_payload(order)
        self.assertEqual(payload['event_id'], f'purchase-{number}')
        self.assertNotIn('263771234567', str(payload))  # only hashes leave the server
        self.assertEqual(len(payload['user_data']['ph'][0]), 64)

    def test_disabled_without_config(self):
        self.add(make_product('Panel', stock=5))
        order = Order.objects.get(order_number=self.checkout().data['order_number'])
        with patch('products_and_services.tasks.send_shop_purchase_event.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                mark_order_paid(order)
        delay.assert_not_called()


class ServerKeyThrottleTests(ShopTestCase):
    @override_settings(SHOP_SERVER_KEY='srv-key')
    def test_storefront_server_bypasses_ip_throttle(self):
        from rest_framework.settings import api_settings
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, 'shop_search': '2/hour'}
        with patch('rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES', rates):
            for _ in range(2):
                self.assertEqual(self.client.get('/crm-api/shop/sections/').status_code, 200)
            self.assertEqual(self.client.get('/crm-api/shop/sections/').status_code, 429)
            ok = self.client.get('/crm-api/shop/sections/', HTTP_X_SHOP_SERVER_KEY='srv-key')
            self.assertEqual(ok.status_code, 200)
            bad = self.client.get('/crm-api/shop/sections/', HTTP_X_SHOP_SERVER_KEY='wrong')
            self.assertEqual(bad.status_code, 429)


class OrderLookupTests(ShopTestCase):
    def test_lookup_by_phone_or_email(self):
        self.add(make_product('Router', stock=3))
        res = self.checkout({**CUSTOMER, 'email': 'tm@example.com'})
        number = res.data['order_number']
        url = '/crm-api/shop/orders/lookup/'
        ok = self.client.post(url, {'order_number': number.lower(), 'contact': '+263 77 123 4567'}, format='json')
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(order_number_from_token(ok.data['order_token']), number)
        self.assertEqual(self.client.post(url, {'order_number': number, 'contact': 'TM@example.com'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, {'order_number': number, 'contact': '0772222222'}, format='json').status_code, 404)
        self.assertEqual(self.client.post(url, {'order_number': 'WA-NOPE', 'contact': '0771234567'}, format='json').status_code, 404)


class HomeMerchandisingTests(ShopTestCase):
    def test_kits_saving_brands_and_real_reviews(self):
        from .models import ProductReview, SolarPackage, SolarPackageProduct
        inverter = make_product('5kVA Inverter', price='800.00', brand='Deye')
        panel = make_product('550W Panel', price='100.00', brand='Jinko')
        make_product('Extra Panel', price='90.00', brand='Jinko')
        kit = SolarPackage.objects.create(name='5kW Home Kit', system_size=Decimal('5'), price=Decimal('1100.00'), is_active=True)
        SolarPackageProduct.objects.create(solar_package=kit, product=inverter, quantity=1)
        SolarPackageProduct.objects.create(solar_package=kit, product=panel, quantity=4)
        ProductReview.objects.create(product=panel, reviewer_name='Rudo Moyo', rating=5, comment='Great output', is_approved=True)
        ProductReview.objects.create(product=panel, reviewer_name='Spam', rating=5, comment='unapproved', is_approved=False)

        data = self.client.get('/crm-api/shop/home/').json()

        self.assertEqual(len(data['kits']), 1)
        k = data['kits'][0]
        self.assertEqual(k['parts_total'], '1200.00')
        self.assertEqual(k['saving'], '100.00')
        self.assertEqual([i['quantity'] for i in k['items']], [1, 4])
        self.assertEqual(data['brands'][0], {'name': 'Jinko', 'count': 2})
        self.assertEqual(data['reviews']['count'], 1)
        self.assertEqual(data['reviews']['highlights'][0]['name'], 'Rudo')  # first name only
        self.assertEqual(len(data['sections']), 6)

    def test_kit_with_unsellable_part_shows_no_saving(self):
        from .models import SolarPackage, SolarPackageProduct
        hidden = make_product('Hidden Battery', price='500.00', published=False)
        kit = SolarPackage.objects.create(name='Kit', system_size=Decimal('3'), price=Decimal('100.00'), is_active=True)
        SolarPackageProduct.objects.create(solar_package=kit, product=hidden, quantity=1)
        k = self.client.get('/crm-api/shop/home/').json()['kits'][0]
        self.assertIsNone(k['saving'])
        self.assertIsNone(k['items'][0]['slug'])
