"""
Server-side Meta Conversions API events for the web shop.

The browser Pixel misses purchases (ad blockers, the customer closes the tab
while approving EcoCash on their phone), and the order is only really paid
when Paynow confirms it on the server. So the Purchase event is sent from
here when payment is confirmed, with the order number as event_id; the
browser sends the same event_id so Meta de-duplicates the two.

Disabled unless META_PIXEL_ID and META_CAPI_ACCESS_TOKEN are set.
"""
import hashlib
import logging
import time

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
GRAPH_VERSION = 'v20.0'


def enabled() -> bool:
    return bool(getattr(settings, 'META_PIXEL_ID', '') and getattr(settings, 'META_CAPI_ACCESS_TOKEN', ''))


def _sha256(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode('utf-8')).hexdigest()


def purchase_payload(order) -> dict:
    user_data = {}
    if order.contact_phone:
        user_data['ph'] = [_sha256(''.join(c for c in order.contact_phone if c.isdigit()))]
    if order.contact_email:
        user_data['em'] = [_sha256(order.contact_email)]
    if order.contact_name:
        parts = order.contact_name.split(' ', 1)
        user_data['fn'] = [_sha256(parts[0])]
        if len(parts) > 1:
            user_data['ln'] = [_sha256(parts[1])]
    if order.delivery_city:
        user_data['ct'] = [_sha256(order.delivery_city.replace(' ', ''))]
    user_data['country'] = [_sha256('zw')]
    items = list(order.items.all())
    shop_url = getattr(settings, 'SHOP_PUBLIC_URL', 'https://hanna.co.zw/shop').rstrip('/')
    return {
        'event_name': 'Purchase',
        'event_time': int(time.time()),
        'event_id': f'purchase-{order.order_number}',
        'action_source': 'website',
        'event_source_url': f'{shop_url}/order/{order.order_number}',
        'user_data': user_data,
        'custom_data': {
            'currency': order.currency or 'USD',
            'value': float(order.amount or 0),
            'order_id': order.order_number,
            'content_type': 'product',
            'contents': [
                {'id': i.product_sku or str(i.product_id), 'quantity': i.quantity, 'item_price': float(i.unit_price)}
                for i in items
            ],
            'num_items': sum(i.quantity for i in items),
        },
    }


def send_purchase(order) -> bool:
    if not enabled():
        return False
    body = {'data': [purchase_payload(order)]}
    test_code = getattr(settings, 'META_CAPI_TEST_EVENT_CODE', '')
    if test_code:
        body['test_event_code'] = test_code
    resp = requests.post(
        f'https://graph.facebook.com/{GRAPH_VERSION}/{settings.META_PIXEL_ID}/events',
        params={'access_token': settings.META_CAPI_ACCESS_TOKEN},
        json=body,
        timeout=15,
    )
    if resp.status_code >= 500:
        raise RuntimeError(f'Conversions API {resp.status_code}')
    if not resp.ok:
        logger.warning('Conversions API rejected purchase for %s: %s', order.order_number, resp.text[:300])
    return resp.ok
