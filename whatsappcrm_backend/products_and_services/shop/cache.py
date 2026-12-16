"""
Versioned, fail-open cache for public shop responses.

Every catalogue write bumps a version number; cache keys include it, so a
product edit is visible on the next request without hunting down keys. If the
cache backend is down the shop keeps working, just uncached.
"""
import hashlib
import logging

from django.conf import settings
from django.core.cache import caches
from django.core.cache.backends.base import InvalidCacheBackendError

logger = logging.getLogger(__name__)
_VERSION_KEY = 'shop:catalog-version'


def _cache():
    try:
        return caches['shop']
    except InvalidCacheBackendError:
        return caches['default']


def catalog_version() -> int:
    try:
        v = _cache().get(_VERSION_KEY)
        if v is None:
            _cache().add(_VERSION_KEY, 1, None)
            v = _cache().get(_VERSION_KEY) or 1
        return int(v)
    except Exception:  # cache down: behave as uncached
        return 0


def bump_catalog_version():
    try:
        c = _cache()
        if not c.add(_VERSION_KEY, 2, None):
            c.incr(_VERSION_KEY)
    except Exception as exc:
        logger.debug('shop cache bump failed: %s', exc)


def make_key(namespace: str, raw: str) -> str:
    digest = hashlib.sha1(raw.encode('utf-8')).hexdigest()
    return f"shop:{namespace}:v{catalog_version()}:{digest}"


def get(key):
    if key.startswith('shop:') and ':v0:' in key:
        return None
    try:
        return _cache().get(key)
    except Exception:
        return None


def set(key, value, timeout=None):
    if ':v0:' in key:
        return
    try:
        _cache().set(key, value, timeout or getattr(settings, 'SHOP_LISTING_CACHE_SECONDS', 120))
    except Exception:
        pass


def add(key, value, timeout):
    try:
        return _cache().add(key, value, timeout)
    except Exception:
        return True
