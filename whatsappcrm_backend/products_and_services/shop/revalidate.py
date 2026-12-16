"""
On-demand revalidation of the Next.js storefront.

When the catalogue changes, the backend asks the storefront to drop its
cached pages (Next.js `revalidateTag`). Debounced: a bulk edit of 300
products sends one request, not 300. If SHOP_REVALIDATE_URL is unset the
storefront simply refreshes on its time-based schedule.
"""
import logging

import requests
from django.conf import settings
from django.db import transaction

from . import cache as shop_cache

logger = logging.getLogger(__name__)
DEBOUNCE_SECONDS = 10


def post_revalidation(tags):
    url = getattr(settings, 'SHOP_REVALIDATE_URL', '')
    secret = getattr(settings, 'SHOP_REVALIDATE_SECRET', '')
    if not url or not secret:
        return False
    resp = requests.post(url, json={'tags': list(tags)}, headers={'x-revalidate-secret': secret}, timeout=10)
    if resp.status_code >= 500:
        raise RuntimeError(f'revalidate failed: {resp.status_code}')
    if resp.status_code >= 400:
        logger.warning('Storefront revalidation rejected (%s): %s', resp.status_code, resp.text[:200])
    return resp.ok


def catalog_changed():
    """Call after any catalogue write. Safe inside or outside a transaction."""
    def _after_commit():
        shop_cache.bump_catalog_version()
        if not getattr(settings, 'SHOP_REVALIDATE_URL', ''):
            return
        if not shop_cache.add('shop:revalidate-pending', 1, DEBOUNCE_SECONDS):
            return
        try:
            from ..tasks import revalidate_shop_pages
            revalidate_shop_pages.apply_async(args=[['shop']], countdown=DEBOUNCE_SECONDS)
        except Exception as exc:  # broker down must not break a product save
            logger.warning('Could not queue storefront revalidation: %s', exc)
    transaction.on_commit(_after_commit)
