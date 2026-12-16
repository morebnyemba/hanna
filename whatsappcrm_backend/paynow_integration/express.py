"""
Start a Paynow Express Checkout payment for an order.

Shared by the legacy initiate-payment endpoint and the shop's pay endpoint so
both create the Payment row, call Paynow and schedule the fallback status poll
the same way. The amount always comes from the order, never from the client.
"""
import logging
import uuid

from django.db import transaction

from customer_data.models import Order, Payment, PaymentStatus
from .services import PaynowService

logger = logging.getLogger(__name__)

PAYNOW_IPN_URL_PATH = '/crm-api/paynow/ipn/'
SUPPORTED_METHODS = ('ecocash', 'omari', 'innbucks', 'telecash')
DEFAULT_PAYER_EMAIL = 'mnyemba@hanna.co.zw'


def payer_email(order, email=''):
    email = (email or '').strip()
    if email:
        return email
    if getattr(order, 'contact_email', ''):
        return order.contact_email
    if order.customer and order.customer.email:
        return order.customer.email
    # Paynow requires an email for mobile transactions; fall back to the merchant's.
    return DEFAULT_PAYER_EMAIL


def start_express_payment(order, *, phone_number, method, email=''):
    """Returns (payment, response_dict, ok)."""
    method = (method or 'ecocash').lower()
    paynow_method = method if method in SUPPORTED_METHODS else 'ecocash'
    reference = f"PAY-{order.order_number}-{uuid.uuid4().hex[:8].upper()}"
    service = PaynowService(ipn_callback_url=PAYNOW_IPN_URL_PATH)

    payment = Payment.objects.create(
        customer=order.customer,
        order=order,
        amount=order.amount,
        currency=order.currency,
        status=PaymentStatus.PENDING,
        payment_method=paynow_method,
        provider_transaction_id=reference,
    )
    result = service.initiate_express_checkout_payment(
        amount=order.amount,
        reference=reference,
        phone_number=phone_number,
        email=payer_email(order, email),
        paynow_method_type=paynow_method,
        description=f"Payment for Order {order.order_number}",
    )

    if not result.get('success'):
        payment.status = PaymentStatus.FAILED
        payment.provider_response = result
        payment.save(update_fields=['status', 'provider_response'])
        return payment, {'success': False, 'message': result.get('message', 'Payment initiation failed')}, False

    payment.poll_url = result.get('poll_url')
    payment.provider_response = result
    payment.save(update_fields=['poll_url', 'provider_response'])
    if payment.poll_url:
        from .tasks import poll_paynow_transaction_status
        payment_id = str(payment.id)
        transaction.on_commit(lambda: poll_paynow_transaction_status.apply_async(args=[payment_id], countdown=90))

    if order.payment_status != Order.PaymentStatus.PENDING:
        order.payment_status = Order.PaymentStatus.PENDING
        order.save(update_fields=['payment_status'])

    data = {
        'success': True,
        'message': result.get('message', 'Payment initiated successfully'),
        'payment_id': str(payment.id),
        'payment_reference': reference,
        'payment_method': paynow_method,
        'poll_url': result.get('poll_url'),
        'paynow_reference': result.get('paynow_reference'),
        'instructions': result.get('instructions', f'Please check your {paynow_method} to complete the payment.'),
    }
    if paynow_method == 'omari' and result.get('requires_otp'):
        data['requires_otp'] = True
        data['otp_message'] = 'Please check your Omari phone for an OTP and enter it below.'
    if paynow_method in ('omari', 'innbucks') and result.get('authorization_code'):
        data['authorization_code'] = result.get('authorization_code')
        data['authorization_expires'] = result.get('authorization_expires')
    if paynow_method == 'innbucks' and result.get('deeplink'):
        data['deeplink'] = result.get('deeplink')
    return payment, data, True
