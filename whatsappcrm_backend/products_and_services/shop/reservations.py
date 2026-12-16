"""
Stock reservations for unpaid web-shop orders.

Checkout deducts stock immediately so two customers can't both pay for the
last unit. An order that is never paid must give that stock back, otherwise
every abandoned EcoCash prompt silently shrinks inventory. Each web-shop order
carries `reservation_expires_at`; a periodic task cancels unpaid orders past
it and restocks their lines. Starting a payment extends the hold so a customer
approving the prompt on their phone isn't cancelled mid-payment.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Greatest
from django.utils import timezone

logger = logging.getLogger(__name__)


def hold_minutes() -> int:
    return int(getattr(settings, 'SHOP_STOCK_HOLD_MINUTES', 30))


def new_hold_expiry():
    return timezone.now() + timedelta(minutes=hold_minutes())


def deduct_stock(lines):
    """lines: iterable of (product_id, variant_id|None, quantity). Callers hold row locks."""
    from ..models import Product, ProductVariant
    for product_id, variant_id, qty in lines:
        Product.objects.filter(pk=product_id).update(
            stock_quantity=Greatest(F('stock_quantity') - qty, 0)
        )
        if variant_id:
            ProductVariant.objects.filter(pk=variant_id).update(
                stock_quantity=Greatest(F('stock_quantity') - qty, 0)
            )


def restock(lines):
    from ..models import Product, ProductVariant
    for product_id, variant_id, qty in lines:
        if product_id:
            Product.objects.filter(pk=product_id).update(stock_quantity=F('stock_quantity') + qty)
        if variant_id:
            ProductVariant.objects.filter(pk=variant_id).update(stock_quantity=F('stock_quantity') + qty)


def _order_lines(order):
    return [(i.product_id, i.variant_id, i.quantity) for i in order.items.all() if i.product_id]


def _lock_and_check(lines):
    """Lock product/variant rows (in id order, to avoid deadlocks) and return shortfalls."""
    from ..models import Product, ProductVariant
    product_ids = sorted({p for p, _, _ in lines})
    variant_ids = sorted({v for _, v, _ in lines if v})
    products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=product_ids).order_by('pk')}
    variants = {v.pk: v for v in ProductVariant.objects.select_for_update().filter(pk__in=variant_ids).order_by('pk')}
    short = []
    for product_id, variant_id, qty in lines:
        if variant_id:
            row = variants.get(variant_id)
        else:
            row = products.get(product_id)
        available = row.stock_quantity if row else 0
        if available < qty:
            short.append((product_id, variant_id, qty, available))
    return products, variants, short


def extend_hold(order):
    """Push the expiry out when a payment starts. No-op for orders without a hold."""
    from customer_data.models import Order
    if order.reservation_expires_at and order.payment_status == Order.PaymentStatus.PENDING:
        order.reservation_expires_at = new_hold_expiry()
        order.save(update_fields=['reservation_expires_at', 'updated_at'])


def try_rereserve(order) -> bool:
    """
    Re-take stock for an order whose hold was released (the customer came back
    to pay late). Returns True if the stock was available and is held again.
    Must run inside a transaction with the order row locked.
    """
    from customer_data.models import Order
    lines = _order_lines(order)
    _, _, short = _lock_and_check(lines)
    if short:
        return False
    deduct_stock(lines)
    order.stock_released_at = None
    order.reservation_expires_at = new_hold_expiry()
    order.stage = Order.Stage.CLOSED_WON
    order.save(update_fields=['stock_released_at', 'reservation_expires_at', 'stage', 'updated_at'])
    return True


def mark_order_paid(order):
    """
    Apply a confirmed payment to an order. Call inside the payment's
    transaction. Clears the hold; if the hold had already been released, takes
    the stock back, or flags the order for staff when there isn't enough left
    (the customer has paid, so a person must fulfil or refund).
    """
    from customer_data.models import Order
    order = Order.objects.select_for_update().get(pk=order.pk)
    fields = ['payment_status', 'reservation_expires_at', 'updated_at']
    order.payment_status = Order.PaymentStatus.PAID
    if order.stock_released_at:
        lines = _order_lines(order)
        _, _, short = _lock_and_check(lines)
        if short:
            order.attention_reason = (
                'Paid after its stock hold expired and not enough stock is left. Fulfil manually or refund.'
            )
            fields.append('attention_reason')
            logger.warning('Order %s paid after release; insufficient stock to re-reserve.', order.order_number)
        else:
            deduct_stock(lines)
        order.stock_released_at = None
        order.stage = Order.Stage.CLOSED_WON
        fields += ['stock_released_at', 'stage']
    order.reservation_expires_at = None
    order.save(update_fields=fields)
    if order.sales_channel == Order.SalesChannel.WEB_SHOP:
        from .conversions import enabled
        if enabled():
            order_id = str(order.pk)

            def _queue():
                try:
                    from ..tasks import send_shop_purchase_event
                    send_shop_purchase_event.delay(order_id)
                except Exception as exc:  # broker down must not affect payment handling
                    logger.warning('Could not queue purchase event for %s: %s', order.order_number, exc)
            transaction.on_commit(_queue)
    return order


def release_expired_reservations(now=None, batch_size: int = 200) -> int:
    """Cancel unpaid web-shop orders whose hold expired and restock them."""
    from customer_data.models import Order, Payment, PaymentStatus
    now = now or timezone.now()
    candidate_ids = list(
        Order.objects.filter(
            reservation_expires_at__lt=now,
            payment_status=Order.PaymentStatus.PENDING,
            stock_released_at__isnull=True,
        ).values_list('pk', flat=True)[:batch_size]
    )
    released = 0
    for pk in candidate_ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().filter(pk=pk).first()
            if (
                order is None
                or order.payment_status != Order.PaymentStatus.PENDING
                or order.stock_released_at is not None
                or order.reservation_expires_at is None
                or order.reservation_expires_at >= now
            ):
                continue
            # A payment that cleared but whose callback hasn't been applied yet
            # must win over the timeout.
            if Payment.objects.filter(order=order, status=PaymentStatus.SUCCESSFUL).exists():
                continue
            restock(_order_lines(order))
            order.stage = Order.Stage.CLOSED_LOST
            order.stock_released_at = now
            order.reservation_expires_at = None
            note = f"[{now:%Y-%m-%d %H:%M}] Unpaid after {hold_minutes()} min: cancelled and stock returned."
            order.notes = f"{order.notes}\n{note}" if order.notes else note
            order.save(update_fields=['stage', 'stock_released_at', 'reservation_expires_at', 'notes', 'updated_at'])
            released += 1
    if released:
        logger.info('Released stock for %s expired unpaid shop orders.', released)
    return released
