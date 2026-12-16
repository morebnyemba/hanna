"""
Signed order access tokens.

An order number alone is short and guessable (WA-XXXXXX), so it must never be
enough to act on an order. Checkout returns a signed token bound to the order
number; paying, polling and viewing a web-shop order require it. No database
column is needed: the signature is verified with SECRET_KEY.
"""
from django.core import signing

_SALT = 'hanna.shop.order-access.v1'
# Long enough for a tracking link in a WhatsApp message to keep working through
# delivery and warranty questions.
MAX_AGE_SECONDS = 180 * 24 * 3600


def make_order_token(order_number: str) -> str:
    return signing.dumps({'o': str(order_number)}, salt=_SALT, compress=True)


def order_number_from_token(token: str):
    """Return the order number a token was issued for, or None if invalid/expired."""
    if not token or not isinstance(token, str) or len(token) > 512:
        return None
    try:
        data = signing.loads(token, salt=_SALT, max_age=MAX_AGE_SECONDS)
    except signing.BadSignature:
        return None
    if not isinstance(data, dict):
        return None
    return data.get('o')


def token_matches(token: str, order_number: str) -> bool:
    return bool(order_number) and order_number_from_token(token) == str(order_number)
