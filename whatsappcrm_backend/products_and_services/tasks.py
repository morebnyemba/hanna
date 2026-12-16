"""
Celery tasks for products_and_services app.
"""
import logging
from celery import shared_task
from typing import Dict, Any

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def task_sync_zoho_products(self) -> Dict[str, Any]:
    """
    Celery task to sync products from Zoho Inventory to the database.
    
    This task wraps the sync logic to run asynchronously, preventing
    the UI from freezing during large syncs.
    
    Returns:
        Dict containing sync statistics and results
    """
    from .services import sync_zoho_products_to_db
    
    logger.info("Starting Zoho product sync task...")
    
    try:
        result = sync_zoho_products_to_db()
        logger.info(f"Zoho sync task completed successfully: {result}")
        return result
    except Exception as e:
        logger.error(f"Zoho sync task failed: {str(e)}")
        # Retry the task if it fails
        raise self.retry(exc=e)


@shared_task(queue='celery')
def check_low_stock_products():
    """
    Check for products with low stock levels and send alerts to admins.
    Should be run daily or multiple times per day via Celery Beat.
    
    Default threshold: Alert when stock_quantity <= 10
    """
    from .models import Product
    from notifications.services import queue_notifications_to_users
    
    logger.info("Starting low stock check task")
    
    try:
        # Configurable threshold (could be moved to settings or database)
        LOW_STOCK_THRESHOLD = 10
        
        # Find products with low stock (active products only)
        low_stock_products = Product.objects.filter(
            is_active=True,
            stock_quantity__lte=LOW_STOCK_THRESHOLD,
            stock_quantity__gt=0  # Don't alert on completely out of stock
        ).select_related('category')
        
        notifications_sent = 0
        
        for product in low_stock_products:
            context = {
                'product_name': product.name,
                'product_sku': product.sku or 'No SKU',
                'stock_quantity': str(product.stock_quantity),
            }
            
            # Send to System Admins and Inventory Manager groups
            queue_notifications_to_users(
                template_name='pfungwa_low_stock_alert',
                group_names=["System Admins", "Inventory Manager"],
                template_context=context
            )
            
            notifications_sent += 1
            logger.info(f"Queued low stock alert for product {product.id} ({product.name}).")
        
        logger.info(f"Low stock check complete. Sent {notifications_sent} alerts.")
        
        return {
            'success': True,
            'alerts_sent': notifications_sent,
            'threshold': LOW_STOCK_THRESHOLD
        }
        
    except Exception as e:
        logger.error(f"Error in low stock check task: {str(e)}")
        raise



# ─── Meta catalog clean-up (kept off the request path) ────────────────────────
#
# Deleting/archiving products used to call the Graph API synchronously inside
# the request, once per product. For bulk operations that means N blocking
# HTTP calls in one request (gunicorn/daphne timeout territory), and if the DB
# transaction later rolled back, Meta would already have lost the item. These
# tasks are enqueued with transaction.on_commit so Meta only changes after the
# DB change is durable.

@shared_task(queue='celery', bind=True, max_retries=3, default_retry_delay=120)
def delete_meta_catalog_entries(self, entries):
    """
    Delete items from the Meta catalog.

    `entries` is a list of {"catalog_id": str, "name": str}. The products no
    longer exist locally, so we pass a lightweight stand-in to the service.
    Entries that fail are retried together; successes are not repeated.
    """
    from types import SimpleNamespace
    from meta_integration.catalog_service import MetaCatalogService

    try:
        service = MetaCatalogService()
    except Exception as exc:  # misconfiguration: nothing to retry against
        logger.error("Meta catalog not configured; cannot delete %d item(s): %s", len(entries), exc)
        return {'deleted': 0, 'failed': len(entries)}

    failed = []
    for entry in entries:
        stub = SimpleNamespace(whatsapp_catalog_id=entry['catalog_id'], name=entry.get('name', ''))
        try:
            service.delete_product_from_catalog(stub)
        except Exception as exc:
            logger.warning("Meta catalog delete failed for %s (%s): %s",
                           entry.get('name'), entry['catalog_id'], exc)
            failed.append(entry)

    if failed and self.request.retries < self.max_retries:
        raise self.retry(args=[failed])
    return {'deleted': len(entries) - len(failed), 'failed': len(failed)}


@shared_task(queue='celery', bind=True, max_retries=3, default_retry_delay=120)
def hide_products_in_meta_catalog(self, product_ids):
    """Set visibility=hidden in Meta for archived products that were synced."""
    from meta_integration.catalog_service import MetaCatalogService
    from .models import Product

    products = list(
        Product.objects.filter(id__in=product_ids)
        .exclude(whatsapp_catalog_id__isnull=True).exclude(whatsapp_catalog_id='')
        .exclude(sku__isnull=True).exclude(sku='')
    )
    if not products:
        return {'hidden': 0}
    try:
        MetaCatalogService().batch_update_products(
            [{'product': p, 'data': {'visibility': 'hidden'}} for p in products]
        )
    except Exception as exc:
        logger.warning("Meta catalog hide failed for %d product(s): %s", len(products), exc)
        raise self.retry(exc=exc)
    return {'hidden': len(products)}


@shared_task(name='products_and_services.release_expired_shop_reservations', queue='celery')
def release_expired_shop_reservations():
    """Cancel unpaid web-shop orders past their stock hold and return the stock."""
    from .shop.reservations import release_expired_reservations
    return release_expired_reservations()


@shared_task(name='products_and_services.revalidate_shop_pages', queue='celery',
             bind=True, max_retries=3, default_retry_delay=30)
def revalidate_shop_pages(self, tags):
    """Ask the Next.js storefront to drop cached pages for these tags."""
    from .shop.revalidate import post_revalidation
    try:
        post_revalidation(tags)
    except Exception as exc:  # network errors: retry, then give up quietly
        raise self.retry(exc=exc)


@shared_task(name='products_and_services.send_shop_purchase_event', queue='celery',
             bind=True, max_retries=5, default_retry_delay=60)
def send_shop_purchase_event(self, order_id):
    """Server-side Meta Purchase event once a web-shop order is paid."""
    from customer_data.models import Order
    from .shop.conversions import send_purchase
    order = Order.objects.filter(pk=order_id).first()
    if order is None:
        return False
    try:
        return send_purchase(order)
    except Exception as exc:
        raise self.retry(exc=exc)
