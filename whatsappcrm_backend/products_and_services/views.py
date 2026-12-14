from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from django.views.decorators.csrf import ensure_csrf_cookie
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
import logging

from django.db import transaction
from django.db.models import Count, Q, ProtectedError, RestrictedError
from django.utils import timezone
from django.utils.text import slugify
from .models import Product, ProductCategory, SerializedItem, Cart, CartItem, ItemLocationHistory, SolarPackage, ProductReview, StockNotification, Coupon, ProductImage
from .serializers import (
    ProductSerializer,
    ProductCategorySerializer,
    SerializedItemSerializer,
    BarcodeScanSerializer,
    BarcodeResponseSerializer,
    CartSerializer,
    CartItemSerializer,
    AddToCartSerializer,
    # Item tracking serializers
    ItemLocationHistorySerializer,
    SerializedItemDetailSerializer,
    ItemTransferSerializer,
    ItemLocationStatsSerializer,
    ItemsNeedingAttentionSerializer,
    # Retailer portal serializers
    RetailerItemCheckoutSerializer,
    RetailerItemCheckinSerializer,
    RetailerAddSerialNumberSerializer,
    RetailerInventoryItemSerializer,
    RetailerDashboardStatsSerializer,
    # Order dispatch serializers
    OrderDispatchSerializer,
    OrderItemScanSerializer,
    DispatchedItemSerializer,
    # Meta catalog sync serializers
    MetaCatalogVisibilitySerializer,
    MetaCatalogBatchUpdateSerializer,
    MetaCatalogProductStatusSerializer,
    MetaCatalogSyncResultSerializer,
    # Solar package serializer
    SolarPackageSerializer,
    # Review and stock notification serializers
    ProductReviewSerializer,
    StockNotificationSerializer,
    # Coupon serializer
    CouponSerializer,
    # Product image serializer
    ProductImageSerializer,
)
from .services import ItemTrackingService
from .sections import (
    SHOP_SECTIONS, build_category_section_map, category_ids_for_sections, section_for_slug,
    ensure_section_categories,
)
from .tasks import hide_products_in_meta_catalog
from django.contrib.auth import get_user_model
from users.permissions import IsRetailer, IsRetailerOrAdmin, IsRetailerBranch, IsRetailerBranchOrAdmin
from meta_integration.catalog_service import MetaCatalogService

User = get_user_model()
logger = logging.getLogger(__name__)


BULK_MAX_IDS = 500


def _parse_bulk_ids(data):
    """Validate {"ids": [...]} -> (deduplicated ordered int list, error_or_None)."""
    raw = data.get('ids') if hasattr(data, 'get') else None
    if not isinstance(raw, list) or not raw:
        return None, '"ids" must be a non-empty list.'
    if len(raw) > BULK_MAX_IDS:
        return None, f'At most {BULK_MAX_IDS} ids per request.'
    ids = []
    for value in raw:
        if isinstance(value, bool):
            return None, 'ids must be integers.'
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            return None, 'ids must be integers.'
    return list(dict.fromkeys(ids)), None


def _as_bool(value):
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def _describe_protected(exc):
    """Turn a ProtectedError into 'Used in 3 order item(s), 1 serialized item(s)'."""
    counts = {}
    for obj in getattr(exc, 'protected_objects', []) or []:
        label = obj._meta.verbose_name
        counts[label] = counts.get(label, 0) + 1
    if not counts:
        return 'Referenced by other records'
    return 'Used in ' + ', '.join(f'{n} {label}(s)' for label, n in sorted(counts.items()))


def _snapshot_product_cascades(product_ids):
    """
    What else disappears with these products (all CASCADE relations an admin
    would care about): solar package memberships, product-specific warranty
    rules, and child modules not themselves selected.
    """
    from warranty.models import WarrantyRule
    from .models import SolarPackageProduct

    packages, rules, modules = {}, {}, {}
    for pid, pkg in SolarPackageProduct.objects.filter(product_id__in=product_ids).values_list(
            'product_id', 'solar_package__name'):
        packages.setdefault(pid, []).append(pkg)
    for pid in WarrantyRule.objects.filter(product_id__in=product_ids).values_list('product_id', flat=True):
        rules[pid] = rules.get(pid, 0) + 1
    for parent_id, name in (Product.objects.filter(parent_product_id__in=product_ids)
                            .exclude(id__in=product_ids).values_list('parent_product_id', 'name')):
        modules.setdefault(parent_id, []).append(name)
    return {'packages': packages, 'rules': rules, 'modules': modules}


def _side_effects_for(snapshot, deleted_ids):
    deleted = set(deleted_ids)
    return {
        'removed_from_solar_packages': sorted({
            pkg for pid, pkgs in snapshot['packages'].items() if pid in deleted for pkg in pkgs
        }),
        'warranty_rules_deleted': sum(n for pid, n in snapshot['rules'].items() if pid in deleted),
        'modules_deleted': sorted({
            name for pid, names in snapshot['modules'].items() if pid in deleted for name in names
        }),
    }


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    
    def get_queryset(self):
        """
        Get products with related data preloaded. Optionally filter by:
        - category_id: Filter by product category
        - is_active: Filter by active status (default: True for public list)
        """
        # Preload every relation the serializer touches (category, images, tags,
        # variants, reviews) so the public shop list does not trigger an N+1 query
        # storm — one extra query per relation instead of one per product.
        queryset = (
            Product.objects
            .select_related('category')
            .prefetch_related('images', 'tags', 'variants', 'reviews', 'compatible_products')
            .all()
        )

        # For anonymous shoppers, only ever expose active, published products.
        # This applies to both `list` and `retrieve` so an unpublished/inactive
        # product cannot be fetched directly by guessing its ID.
        if self.action in ('list', 'retrieve') and not self.request.user.is_authenticated:
            queryset = queryset.filter(is_active=True, published=True)

        # Allow filtering by category
        category_id = self.request.query_params.get('category_id')
        if category_id:
            queryset = queryset.filter(category_id=category_id)

        # Allow filtering by shop section (solar, appliances, phones, ...):
        # every product whose category sits anywhere under that section's root.
        # Comma-separated for several sections at once.
        section = self.request.query_params.get('section')
        if section:
            keys = [k.strip().lower() for k in section.split(',') if k.strip()]
            queryset = queryset.filter(category_id__in=category_ids_for_sections(keys))

        # Allow filtering by is_active
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        # Allow filtering by published (shop visibility)
        published = self.request.query_params.get('published')
        if published is not None:
            queryset = queryset.filter(published=published.lower() == 'true')

        # Allow filtering by featured
        featured = self.request.query_params.get('featured')
        if featured is not None:
            queryset = queryset.filter(featured=featured.lower() == 'true')

        return queryset
    
    def get_permissions(self):
        """
        Public read access (list, retrieve). Every write — create, update,
        delete, bulk operations, Meta catalog actions — is staff-only: client,
        retailer and technician accounts are authenticated too, and must not be
        able to edit or delete the catalogue. (Manufacturers manage their own
        products through /crm-api/manufacturer/products/.)
        """
        if self.action in ['list', 'retrieve']:
            return [permissions.AllowAny()]
        return [permissions.IsAdminUser()]

    @action(detail=False, methods=['post'], url_path='bulk-delete')
    def bulk_delete(self, request):
        """
        POST /crm-api/products/products/bulk-delete/
        Body: {"ids": [1, 2, 3], "archive_protected": true, "dry_run": false}

        Products referenced by order history or serialized stock are PROTECTed
        by the database: deleting them would mean destroying sales records.
        With `archive_protected` (default true) they are instead deactivated
        and unpublished — gone from the shop and hidden in the WhatsApp
        catalogue, while past orders and warranties stay intact.

        `dry_run: true` performs the exact same work inside a transaction and
        rolls it back, so the preview cannot drift from what a real run does.
        Meta catalogue clean-up is only queued after a real commit.

        Response: {deleted, archived, blocked, not_found, side_effects, dry_run}
        """
        ids, error = _parse_bulk_ids(request.data)
        if error:
            return Response({'error': error}, status=status.HTTP_400_BAD_REQUEST)
        archive_protected = _as_bool(request.data.get('archive_protected', True))
        dry_run = _as_bool(request.data.get('dry_run', False))

        products = {p.pk: p for p in Product.objects.filter(id__in=ids)}
        deleted, archived, blocked = [], [], []
        # Snapshot cascades *before* deleting: afterwards those rows are gone.
        cascade_snapshot = _snapshot_product_cascades(list(products))

        with transaction.atomic():
            for pk in ids:
                product = products.get(pk)
                if product is None:
                    continue
                try:
                    # Savepoint per product: a protected one never undoes the others.
                    with transaction.atomic():
                        product.delete()
                    deleted.append(pk)
                except (ProtectedError, RestrictedError) as exc:
                    entry = {'id': pk, 'name': product.name, 'reason': _describe_protected(exc)}
                    (archived if archive_protected else blocked).append(entry)

            side_effects = _side_effects_for(cascade_snapshot, deleted)

            if archived:
                archived_ids = [a['id'] for a in archived]
                # queryset.update() on purpose: it skips post_save, which would
                # otherwise make one synchronous Meta API call per product.
                Product.objects.filter(id__in=archived_ids).update(
                    is_active=False, published=False, featured=False, updated_at=timezone.now(),
                )
                transaction.on_commit(lambda: hide_products_in_meta_catalog.delay(archived_ids))

            if dry_run:
                transaction.set_rollback(True)

        if not dry_run:
            logger.info(
                "User %s bulk product delete: deleted=%s archived=%s blocked=%s",
                request.user.pk, deleted, [a['id'] for a in archived], [b['id'] for b in blocked],
            )
        return Response({
            'dry_run': dry_run,
            'deleted': deleted,
            'archived': archived,
            'blocked': blocked,
            'not_found': [pk for pk in ids if pk not in products],
            'side_effects': side_effects,
        })

    @action(detail=False, methods=['post'], url_path='bulk-update')
    def bulk_update(self, request):
        """
        POST /crm-api/products/products/bulk-update/
        Body: {"ids": [1, 2, 3], "changes": {"category_id": 7, "published": true}}

        Allowed changes: category_id (int or null), published, featured.
        Used to move existing products into a new section (e.g. Appliances)
        and to publish/unpublish many products at once.
        """
        ids, error = _parse_bulk_ids(request.data)
        if error:
            return Response({'error': error}, status=status.HTTP_400_BAD_REQUEST)

        changes = request.data.get('changes')
        if not isinstance(changes, dict) or not changes:
            return Response({'error': '"changes" must be a non-empty object.'}, status=status.HTTP_400_BAD_REQUEST)
        unknown = set(changes) - {'category_id', 'published', 'featured'}
        if unknown:
            return Response({'error': f'Unsupported field(s): {", ".join(sorted(unknown))}.'},
                            status=status.HTTP_400_BAD_REQUEST)

        updates = {}
        if 'category_id' in changes:
            cat_id = changes['category_id']
            if cat_id is not None:
                try:
                    cat_id = int(cat_id)
                except (TypeError, ValueError):
                    return Response({'error': 'category_id must be an integer or null.'}, status=status.HTTP_400_BAD_REQUEST)
                if not ProductCategory.objects.filter(pk=cat_id).exists():
                    return Response({'error': f'Category {cat_id} does not exist.'}, status=status.HTTP_400_BAD_REQUEST)
            updates['category_id'] = cat_id
        for flag in ('published', 'featured'):
            if flag in changes:
                if not isinstance(changes[flag], bool):
                    return Response({'error': f'{flag} must be true or false.'}, status=status.HTTP_400_BAD_REQUEST)
                updates[flag] = changes[flag]

        updates['updated_at'] = timezone.now()
        updated = Product.objects.filter(id__in=ids).update(**updates)
        logger.info("User %s bulk product update %s on %s", request.user.pk, changes, ids)
        return Response({'updated': updated, 'not_found': max(len(ids) - updated, 0)})

    @action(detail=True, methods=['post'], url_path='meta-sync')
    def meta_sync(self, request, pk=None):
        """
        Manually trigger sync of a product to Meta Catalog.
        Creates the product if it doesn't exist, updates if it does.
        
        POST /crm-api/products/products/{id}/meta-sync/
        """
        product = self.get_object()
        
        if not product.sku:
            return Response(
                {'error': 'Product does not have a SKU. SKU is required for Meta Catalog sync.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not product.is_active:
            return Response(
                {'error': 'Product is not active. Only active products can be synced to Meta Catalog.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            service = MetaCatalogService()
            result = service.sync_product_update(product)
            
            # Refresh from DB to get updated catalog_id
            product.refresh_from_db()
            
            return Response({
                'success': True,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'catalog_id': product.whatsapp_catalog_id,
                'message': 'Product synced to Meta Catalog successfully',
                'meta_response': result
            })
        except ValueError as e:
            return Response({
                'success': False,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'error': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                'success': False,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'error': f'Unexpected error: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'], url_path='meta-visibility')
    def meta_visibility(self, request, pk=None):
        """
        Set the visibility of a product in Meta Catalog.
        
        POST /crm-api/products/products/{id}/meta-visibility/
        Body: {
            "visibility": "published"  // or "hidden"
        }
        """
        product = self.get_object()
        serializer = MetaCatalogVisibilitySerializer(data=request.data)
        
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        if not product.whatsapp_catalog_id:
            return Response(
                {'error': 'Product has not been synced to Meta Catalog yet. Sync the product first.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        visibility = serializer.validated_data['visibility']
        
        try:
            service = MetaCatalogService()
            result = service.set_product_visibility(product, visibility)
            
            return Response({
                'success': True,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'visibility': visibility,
                'message': f'Product visibility set to "{visibility}" successfully',
                'meta_response': result
            })
        except ValueError as e:
            return Response({
                'success': False,
                'product_id': product.id,
                'product_name': product.name,
                'error': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                'success': False,
                'product_id': product.id,
                'product_name': product.name,
                'error': f'Unexpected error: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['get'], url_path='meta-status')
    def meta_status(self, request, pk=None):
        """
        Get the current status of a product in Meta Catalog.
        
        GET /crm-api/products/products/{id}/meta-status/
        """
        product = self.get_object()
        
        if not product.whatsapp_catalog_id:
            return Response({
                'synced': False,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'message': 'Product has not been synced to Meta Catalog yet.',
                'local_sync_info': {
                    'sync_attempts': product.meta_sync_attempts,
                    'last_error': product.meta_sync_last_error,
                    'last_attempt': product.meta_sync_last_attempt,
                    'last_success': product.meta_sync_last_success
                }
            })
        
        try:
            service = MetaCatalogService()
            meta_data = service.get_product_from_catalog(product)
            
            return Response({
                'synced': True,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'catalog_id': product.whatsapp_catalog_id,
                'meta_catalog_data': meta_data,
                'local_sync_info': {
                    'sync_attempts': product.meta_sync_attempts,
                    'last_error': product.meta_sync_last_error,
                    'last_attempt': product.meta_sync_last_attempt,
                    'last_success': product.meta_sync_last_success
                }
            })
        except ValueError as e:
            return Response({
                'synced': True,
                'product_id': product.id,
                'product_name': product.name,
                'sku': product.sku,
                'catalog_id': product.whatsapp_catalog_id,
                'error': str(e),
                'message': 'Product has a catalog ID but could not fetch status from Meta',
                'local_sync_info': {
                    'sync_attempts': product.meta_sync_attempts,
                    'last_error': product.meta_sync_last_error,
                    'last_attempt': product.meta_sync_last_attempt,
                    'last_success': product.meta_sync_last_success
                }
            }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=False, methods=['post'], url_path='meta-batch-visibility')
    def meta_batch_visibility(self, request):
        """
        Set visibility for multiple products in Meta Catalog.
        
        POST /crm-api/products/products/meta-batch-visibility/
        Body: {
            "product_ids": [1, 2, 3],
            "visibility": "published"  // or "hidden"
        }
        """
        serializer = MetaCatalogBatchUpdateSerializer(data=request.data)
        
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        product_ids = serializer.validated_data['product_ids']
        visibility = serializer.validated_data.get('visibility')
        
        if not visibility:
            return Response(
                {'error': 'visibility field is required for batch visibility update'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        products = Product.objects.filter(id__in=product_ids)
        
        # Build updates list
        updates = []
        skipped = []
        
        for product in products:
            if not product.sku:
                skipped.append({
                    'product_id': product.id,
                    'product_name': product.name,
                    'reason': 'No SKU'
                })
                continue
            
            if not product.whatsapp_catalog_id:
                skipped.append({
                    'product_id': product.id,
                    'product_name': product.name,
                    'reason': 'Not synced to Meta Catalog'
                })
                continue
            
            updates.append({
                'product': product,
                'data': {'visibility': visibility}
            })
        
        if not updates:
            return Response({
                'success': False,
                'message': 'No products eligible for batch update',
                'skipped': skipped
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            service = MetaCatalogService()
            result = service.batch_update_products(updates)
            
            return Response({
                'success': True,
                'updated_count': len(updates),
                'visibility': visibility,
                'skipped': skipped,
                'meta_response': result
            })
        except ValueError as e:
            return Response({
                'success': False,
                'error': str(e),
                'skipped': skipped
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({
                'success': False,
                'error': f'Unexpected error: {str(e)}',
                'skipped': skipped
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['post'], url_path='meta-batch-sync')
    def meta_batch_sync(self, request):
        """
        Sync multiple products to Meta Catalog.
        
        POST /crm-api/products/products/meta-batch-sync/
        Body: {
            "product_ids": [1, 2, 3]
        }
        """
        serializer = MetaCatalogBatchUpdateSerializer(data=request.data)
        
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        product_ids = serializer.validated_data['product_ids']
        products = Product.objects.filter(id__in=product_ids)
        results = []
        
        service = MetaCatalogService()
        
        for product in products:
            if not product.sku:
                results.append({
                    'success': False,
                    'product_id': product.id,
                    'product_name': product.name,
                    'sku': None,
                    'error': 'No SKU'
                })
                continue
            
            if not product.is_active:
                results.append({
                    'success': False,
                    'product_id': product.id,
                    'product_name': product.name,
                    'sku': product.sku,
                    'error': 'Product is not active'
                })
                continue
            
            try:
                result = service.sync_product_update(product)
                product.refresh_from_db()
                
                results.append({
                    'success': True,
                    'product_id': product.id,
                    'product_name': product.name,
                    'sku': product.sku,
                    'catalog_id': product.whatsapp_catalog_id,
                    'message': 'Synced successfully'
                })
            except Exception as e:
                results.append({
                    'success': False,
                    'product_id': product.id,
                    'product_name': product.name,
                    'sku': product.sku,
                    'error': str(e)
                })
        
        success_count = sum(1 for r in results if r.get('success'))
        
        return Response({
            'total': len(results),
            'success_count': success_count,
            'failure_count': len(results) - success_count,
            'results': results
        })

class ProductCategoryViewSet(viewsets.ModelViewSet):
    queryset = ProductCategory.objects.all()
    serializer_class = ProductCategorySerializer
    
    def get_permissions(self):
        """
        Public read access (list, retrieve, sections); all writes are staff-only.
        """
        if self.action in ['list', 'retrieve', 'sections']:
            return [permissions.AllowAny()]
        return [permissions.IsAdminUser()]

    @action(detail=False, methods=['get'], url_path='sections')
    def sections(self, request):
        """
        GET /crm-api/products/categories/sections/

        The storefront sections and the root category that backs each one
        (null if it has not been created yet — run `seed_shop_sections`).
        """
        section_map = build_category_section_map()
        roots = {
            section_map.get(c.pk): c
            for c in ProductCategory.objects.filter(parent__isnull=True)
            if section_map.get(c.pk)
        }
        data = []
        for key, spec in SHOP_SECTIONS.items():
            root = roots.get(key)
            data.append({
                'key': key,
                'name': spec['name'],
                'category_id': root.pk if root else None,
                'category_name': root.name if root else None,
            })
        return Response(data)

    @action(detail=False, methods=['post'], url_path='sections/create-missing')
    def create_missing_sections(self, request):
        """
        POST /crm-api/products/categories/sections/create-missing/

        Same as `manage.py seed_shop_sections`: creates any missing top-level
        section categories. Idempotent; staff only.
        """
        with transaction.atomic():
            report = ensure_section_categories()
        logger.info("User %s ran create-missing-sections: %s", request.user.pk, report)
        return Response(report)

    @action(detail=False, methods=['post'], url_path='bulk-delete')
    def bulk_delete(self, request):
        """
        POST /crm-api/products/categories/bulk-delete/
        Body: {"ids": [1, 2, 3], "dry_run": false}

        Products in a deleted category are kept and become uncategorised, and
        sub-categories move up to the top level (both SET_NULL). Warranty rules
        attached to the category are deleted with it (CASCADE) — reported in
        `side_effects` so the admin sees it before confirming.
        """
        from warranty.models import WarrantyRule

        ids, error = _parse_bulk_ids(request.data)
        if error:
            return Response({'error': error}, status=status.HTTP_400_BAD_REQUEST)
        dry_run = _as_bool(request.data.get('dry_run', False))

        found = list(ProductCategory.objects.filter(id__in=ids).annotate(n_products=Count('products')))
        found_ids = sorted(c.pk for c in found)
        side_effects = {
            'products_uncategorised': sum(c.n_products for c in found),
            'subcategories_moved_to_top_level': ProductCategory.objects
                .filter(parent_id__in=found_ids).exclude(id__in=found_ids).count(),
            'warranty_rules_deleted': WarrantyRule.objects.filter(product_category_id__in=found_ids).count(),
            # Deleting a section's root category removes that shop section.
            'shop_sections_removed': sorted({
                section_for_slug(slugify(c.name)) for c in found if c.parent_id is None
            } - {None}),
        }

        if not dry_run:
            with transaction.atomic():
                ProductCategory.objects.filter(id__in=found_ids).delete()
            logger.info("User %s bulk-deleted categories %s", request.user.pk, found_ids)

        return Response({
            'dry_run': dry_run,
            'deleted': found_ids,
            'not_found': sorted(set(ids) - set(found_ids)),
            'side_effects': side_effects,
        })


class SerializedItemViewSet(viewsets.ModelViewSet):
    queryset = SerializedItem.objects.all()
    serializer_class = SerializedItemSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        """Filter queryset based on query parameters"""
        queryset = super().get_queryset().select_related('product', 'order_item')
        
        # Filter by product type for technician installation
        product_type = self.request.query_params.get('product_type')
        if product_type:
            queryset = queryset.filter(product__product_type=product_type)
        
        # Filter by status
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        # Filter by availability (not already assigned to installation)
        available_only = self.request.query_params.get('available_only')
        if available_only and available_only.lower() == 'true':
            queryset = queryset.filter(
                status=SerializedItem.Status.IN_STOCK,
                installation_system_records__isnull=True
            )
        
        return queryset
    
    @action(detail=False, methods=['post'], url_path='validate-serial-number')
    def validate_serial_number(self, request):
        """
        Validate a serial number for installation assignment.
        
        POST /crm-api/products/serialized-items/validate-serial-number/
        Body: {
            "serial_number": "SN12345",
            "product_type": "hardware",  // optional filter
            "installation_id": "uuid"    // optional - check if not already in this installation
        }
        
        Returns:
        - exists: boolean
        - valid: boolean (exists and not already assigned)
        - item: SerializedItem data if found
        - already_assigned: boolean
        - assigned_to: installation details if assigned
        - errors: list of validation errors
        """
        serial_number = request.data.get('serial_number')
        product_type = request.data.get('product_type')
        installation_id = request.data.get('installation_id')
        
        if not serial_number:
            return Response(
                {'error': 'serial_number is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        errors = []
        
        # Check if serial number exists
        try:
            item = SerializedItem.objects.select_related('product').get(
                serial_number=serial_number
            )
        except SerializedItem.DoesNotExist:
            return Response({
                'exists': False,
                'valid': False,
                'item': None,
                'already_assigned': False,
                'assigned_to': None,
                'errors': ['Serial number does not exist in database']
            }, status=status.HTTP_404_NOT_FOUND)
        
        # Validate product type if specified
        if product_type and item.product.product_type != product_type:
            errors.append(
                f'Product type mismatch. Expected {product_type}, got {item.product.product_type}'
            )
        
        # Check if already assigned to an installation
        assigned_installations = item.installation_system_records.all()
        already_assigned = assigned_installations.exists()
        assigned_to = None
        
        if already_assigned:
            # Check if it's assigned to a different installation
            if installation_id:
                is_in_current = assigned_installations.filter(id=installation_id).exists()
                if not is_in_current:
                    installation = assigned_installations.first()
                    assigned_to = {
                        'installation_id': str(installation.id),
                        'short_id': installation.short_id,
                        'customer_name': installation.customer.get_full_name(),
                        'installation_type': installation.get_installation_type_display(),
                        'status': installation.get_installation_status_display()
                    }
                    errors.append(
                        f'Serial number already assigned to installation {assigned_to["short_id"]}'
                    )
            else:
                installation = assigned_installations.first()
                assigned_to = {
                    'installation_id': str(installation.id),
                    'short_id': installation.short_id,
                    'customer_name': installation.customer.get_full_name(),
                    'installation_type': installation.get_installation_type_display(),
                    'status': installation.get_installation_status_display()
                }
                errors.append(
                    f'Serial number already assigned to installation {assigned_to["short_id"]}'
                )
        
        # Item is valid if it exists and passes all checks
        is_valid = len(errors) == 0
        
        return Response({
            'exists': True,
            'valid': is_valid,
            'item': SerializedItemSerializer(item).data,
            'already_assigned': already_assigned,
            'assigned_to': assigned_to,
            'errors': errors
        }, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['post'], url_path='lookup-by-barcode')
    def lookup_by_barcode(self, request):
        """
        Lookup serial number by barcode scan.
        
        POST /crm-api/products/serialized-items/lookup-by-barcode/
        Body: {
            "barcode": "123456789",
            "product_type": "hardware"  // optional filter
        }
        
        Returns SerializedItem if found, or searches Product by barcode.
        """
        barcode = request.data.get('barcode')
        product_type = request.data.get('product_type')
        
        if not barcode:
            return Response(
                {'error': 'barcode is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Try to find SerializedItem by barcode
        try:
            item = SerializedItem.objects.select_related('product').get(barcode=barcode)
            
            # Filter by product type if specified
            if product_type and item.product.product_type != product_type:
                return Response({
                    'found': True,
                    'type': 'serialized_item',
                    'item': SerializedItemSerializer(item).data,
                    'warning': f'Product type mismatch. Expected {product_type}, got {item.product.product_type}'
                }, status=status.HTTP_200_OK)
            
            return Response({
                'found': True,
                'type': 'serialized_item',
                'item': SerializedItemSerializer(item).data,
                'message': 'Serial number found by barcode'
            }, status=status.HTTP_200_OK)
        except SerializedItem.DoesNotExist:
            pass
        
        # Try to find SerializedItem by serial_number (barcode might be serial)
        try:
            item = SerializedItem.objects.select_related('product').get(serial_number=barcode)
            
            if product_type and item.product.product_type != product_type:
                return Response({
                    'found': True,
                    'type': 'serialized_item',
                    'item': SerializedItemSerializer(item).data,
                    'warning': f'Product type mismatch. Expected {product_type}, got {item.product.product_type}'
                }, status=status.HTTP_200_OK)
            
            return Response({
                'found': True,
                'type': 'serialized_item',
                'item': SerializedItemSerializer(item).data,
                'message': 'Serial number found by serial number match'
            }, status=status.HTTP_200_OK)
        except SerializedItem.DoesNotExist:
            pass
        
        # Try to find Product by barcode (might be scanning product for first time)
        try:
            product = Product.objects.get(barcode=barcode)
            
            if product_type and product.product_type != product_type:
                return Response({
                    'found': True,
                    'type': 'product',
                    'product': ProductSerializer(product).data,
                    'warning': f'Product type mismatch. Expected {product_type}, got {product.product_type}',
                    'message': 'Product found, but no serialized item exists yet'
                }, status=status.HTTP_200_OK)
            
            return Response({
                'found': True,
                'type': 'product',
                'product': ProductSerializer(product).data,
                'message': 'Product found, but no serialized item exists yet'
            }, status=status.HTTP_200_OK)
        except Product.DoesNotExist:
            pass
        
        # Nothing found
        return Response({
            'found': False,
            'type': None,
            'message': f'No item or product found with barcode: {barcode}'
        }, status=status.HTTP_404_NOT_FOUND)
    
    @action(detail=False, methods=['post'], url_path='batch-capture')
    def batch_capture(self, request):
        """
        Batch capture multiple serial numbers for an installation.
        
        POST /crm-api/products/serialized-items/batch-capture/
        Body: {
            "installation_id": "uuid",
            "serial_numbers": [
                {
                    "serial_number": "SN123",
                    "product_id": 1,
                    "barcode": "123456",  // optional
                    "notes": "Panel 1"    // optional
                },
                ...
            ]
        }
        
        Returns:
        - success_count: number of items successfully captured
        - error_count: number of items that failed
        - results: array of results for each serial number
        """
        from installation_systems.models import InstallationSystemRecord
        
        installation_id = request.data.get('installation_id')
        serial_numbers = request.data.get('serial_numbers', [])
        
        if not installation_id:
            return Response(
                {'error': 'installation_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not serial_numbers or not isinstance(serial_numbers, list):
            return Response(
                {'error': 'serial_numbers must be a non-empty list'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Get the installation
        try:
            installation = InstallationSystemRecord.objects.get(id=installation_id)
        except InstallationSystemRecord.DoesNotExist:
            return Response(
                {'error': 'Installation not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Check permission - must be technician assigned to installation or admin
        if not (request.user.is_staff or request.user.is_superuser):
            if not hasattr(request.user, 'technician_profile'):
                return Response(
                    {'error': 'Only technicians or admins can capture serial numbers'},
                    status=status.HTTP_403_FORBIDDEN
                )
            
            technician = request.user.technician_profile
            if not installation.technicians.filter(id=technician.id).exists():
                return Response(
                    {'error': 'You are not assigned to this installation'},
                    status=status.HTTP_403_FORBIDDEN
                )
        
        # Process each serial number
        results = []
        success_count = 0
        error_count = 0
        
        for sn_data in serial_numbers:
            serial_number = sn_data.get('serial_number')
            product_id = sn_data.get('product_id')
            barcode = sn_data.get('barcode')
            notes = sn_data.get('notes', '')
            
            if not serial_number:
                results.append({
                    'serial_number': None,
                    'success': False,
                    'error': 'Serial number is required'
                })
                error_count += 1
                continue
            
            try:
                # Try to find existing item
                item = SerializedItem.objects.select_related('product').get(
                    serial_number=serial_number
                )
                
                # Check if already assigned to this installation
                if installation.installed_components.filter(id=item.id).exists():
                    results.append({
                        'serial_number': serial_number,
                        'success': True,
                        'already_added': True,
                        'item': SerializedItemSerializer(item).data,
                        'message': 'Item already added to this installation'
                    })
                    success_count += 1
                    continue
                
                # Check if assigned to another installation
                other_installations = item.installation_system_records.exclude(id=installation_id)
                if other_installations.exists():
                    other = other_installations.first()
                    results.append({
                        'serial_number': serial_number,
                        'success': False,
                        'error': f'Item already assigned to installation {other.short_id}'
                    })
                    error_count += 1
                    continue
                
                # Add to installation
                installation.installed_components.add(item)
                
                results.append({
                    'serial_number': serial_number,
                    'success': True,
                    'item': SerializedItemSerializer(item).data,
                    'message': 'Item added to installation'
                })
                success_count += 1
                
            except SerializedItem.DoesNotExist:
                # Create new item if product_id provided
                if product_id:
                    try:
                        product = Product.objects.get(id=product_id)
                        
                        # Create new serialized item
                        item = SerializedItem.objects.create(
                            product=product,
                            serial_number=serial_number,
                            barcode=barcode or None,
                            status=SerializedItem.Status.IN_STOCK,
                            current_location=SerializedItem.Location.CUSTOMER,
                            location_notes=notes
                        )
                        
                        # Add to installation
                        installation.installed_components.add(item)
                        
                        results.append({
                            'serial_number': serial_number,
                            'success': True,
                            'created': True,
                            'item': SerializedItemSerializer(item).data,
                            'message': 'New item created and added to installation'
                        })
                        success_count += 1
                        
                    except Product.DoesNotExist:
                        results.append({
                            'serial_number': serial_number,
                            'success': False,
                            'error': 'Product not found'
                        })
                        error_count += 1
                else:
                    results.append({
                        'serial_number': serial_number,
                        'success': False,
                        'error': 'Serial number not found and no product_id provided to create new item'
                    })
                    error_count += 1
        
        return Response({
            'success_count': success_count,
            'error_count': error_count,
            'total': len(serial_numbers),
            'results': results
        }, status=status.HTTP_200_OK)

class BarcodeScanViewSet(viewsets.ViewSet):
    """
    ViewSet for barcode scanning operations.
    Provides endpoints to scan and lookup products/items by barcode.
    """
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['post'], url_path='scan')
    def scan_barcode(self, request):
        """
        Scan a barcode and return product or serialized item information.
        
        POST /crm-api/products/barcode/scan/
        Body: {
            "barcode": "123456789",
            "scan_type": "product" or "serialized_item"
        }
        """
        serializer = BarcodeScanSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        barcode_value = serializer.validated_data['barcode']
        scan_type = serializer.validated_data.get('scan_type', 'product')

        # Try to find the item by barcode
        if scan_type == 'product':
            try:
                product = Product.objects.get(barcode=barcode_value)
                product_data = ProductSerializer(product).data
                response_data = {
                    'found': True,
                    'item_type': 'product',
                    'data': product_data,
                    'message': f'Product found: {product.name}'
                }
                return Response(response_data, status=status.HTTP_200_OK)
            except Product.DoesNotExist:
                # Also try by SKU as fallback
                try:
                    product = Product.objects.get(sku=barcode_value)
                    product_data = ProductSerializer(product).data
                    response_data = {
                        'found': True,
                        'item_type': 'product',
                        'data': product_data,
                        'message': f'Product found by SKU: {product.name}'
                    }
                    return Response(response_data, status=status.HTTP_200_OK)
                except Product.DoesNotExist:
                    pass

        elif scan_type == 'serialized_item':
            try:
                item = SerializedItem.objects.select_related('product').get(barcode=barcode_value)
                item_data = SerializedItemSerializer(item).data
                response_data = {
                    'found': True,
                    'item_type': 'serialized_item',
                    'data': item_data,
                    'message': f'Serialized item found: {item.product.name} (SN: {item.serial_number})'
                }
                return Response(response_data, status=status.HTTP_200_OK)
            except SerializedItem.DoesNotExist:
                # Also try by serial number as fallback
                try:
                    item = SerializedItem.objects.select_related('product').get(serial_number=barcode_value)
                    item_data = SerializedItemSerializer(item).data
                    response_data = {
                        'found': True,
                        'item_type': 'serialized_item',
                        'data': item_data,
                        'message': f'Serialized item found by serial number: {item.product.name}'
                    }
                    return Response(response_data, status=status.HTTP_200_OK)
                except SerializedItem.DoesNotExist:
                    pass

        # If nothing found, return not found response
        response_data = {
            'found': False,
            'item_type': None,
            'data': None,
            'message': f'No {scan_type} found with barcode: {barcode_value}'
        }
        return Response(response_data, status=status.HTTP_404_NOT_FOUND)

    @action(detail=False, methods=['post'], url_path='lookup')
    def lookup_barcode(self, request):
        """
        More flexible lookup that searches across both products and serialized items.
        
        POST /crm-api/products/barcode/lookup/
        Body: {
            "barcode": "123456789"
        }
        """
        barcode_value = request.data.get('barcode')
        if not barcode_value:
            return Response(
                {'error': 'Barcode is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        results = []

        # Search products by barcode
        products = Product.objects.filter(barcode=barcode_value)
        for product in products:
            results.append({
                'type': 'product',
                'data': ProductSerializer(product).data
            })

        # Search products by SKU
        products_by_sku = Product.objects.filter(sku=barcode_value)
        for product in products_by_sku:
            # Avoid duplicates
            if not any(r['data']['id'] == product.id and r['type'] == 'product' for r in results):
                results.append({
                    'type': 'product_by_sku',
                    'data': ProductSerializer(product).data
                })

        # Search serialized items by barcode
        items = SerializedItem.objects.select_related('product').filter(barcode=barcode_value)
        for item in items:
            results.append({
                'type': 'serialized_item',
                'data': SerializedItemSerializer(item).data
            })

        # Search serialized items by serial number
        items_by_sn = SerializedItem.objects.select_related('product').filter(serial_number=barcode_value)
        for item in items_by_sn:
            # Avoid duplicates
            if not any(r['data']['id'] == item.id and r['type'] == 'serialized_item' for r in results):
                results.append({
                    'type': 'serialized_item_by_serial',
                    'data': SerializedItemSerializer(item).data
                })

        if results:
            return Response({
                'found': True,
                'count': len(results),
                'results': results,
                'message': f'Found {len(results)} item(s) matching barcode: {barcode_value}'
            }, status=status.HTTP_200_OK)
        else:
            return Response({
                'found': False,
                'count': 0,
                'results': [],
                'message': f'No items found matching barcode: {barcode_value}'
            }, status=status.HTTP_404_NOT_FOUND)


# Lightweight endpoint to set CSRF cookie for SPA frontends
@api_view(['GET'])
@permission_classes([permissions.AllowAny])
@ensure_csrf_cookie
def csrf_cookie(request):
    import logging
    logger = logging.getLogger(__name__)
    # Explicitly get the token to ensure the cookie is set in the response
    token = get_token(request)
    logger.info(f"CSRF cookie endpoint called. Token: {token[:10]}...")
    return Response({'detail': 'CSRF cookie set', 'token': token})

class CartViewSet(viewsets.ViewSet):
    """
    ViewSet for shopping cart operations.
    Supports both authenticated users and guest sessions.
    """
    permission_classes = [permissions.AllowAny]

    def _get_or_create_cart(self, request):
        """Get or create a cart for the current user or session."""
        if request.user.is_authenticated:
            cart, created = Cart.objects.get_or_create(user=request.user)
        else:
            # For guest users, use session key
            session_key = request.session.session_key
            if not session_key:
                request.session.create()
                session_key = request.session.session_key
            cart, created = Cart.objects.get_or_create(session_key=session_key)
        return cart

    def list(self, request):
        """Get the current user's/session's cart."""
        cart = self._get_or_create_cart(request)
        serializer = CartSerializer(cart)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='add')
    def add_to_cart(self, request):
        """
        Add a product to the cart or update quantity if it already exists.
        
        POST /crm-api/products/cart/add/
        Body: {
            "product_id": 1,
            "quantity": 2
        }
        """
        serializer = AddToCartSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        product_id = serializer.validated_data['product_id']
        quantity = serializer.validated_data['quantity']

        # Get or create cart
        cart = self._get_or_create_cart(request)

        # Get product
        try:
            product = Product.objects.get(id=product_id, is_active=True)
        except Product.DoesNotExist:
            return Response(
                {'error': 'Product not found or not available'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Check stock availability
        if product.stock_quantity < quantity:
            return Response(
                {'error': f'Only {product.stock_quantity} items available in stock'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Add or update cart item
        cart_item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            defaults={'quantity': quantity}
        )

        if not created:
            # Update quantity if item already exists
            new_quantity = cart_item.quantity + quantity
            if product.stock_quantity < new_quantity:
                return Response(
                    {'error': f'Only {product.stock_quantity} items available in stock'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            cart_item.quantity = new_quantity
            cart_item.save()

        # Return updated cart
        cart_serializer = CartSerializer(cart)
        return Response({
            'message': f'Added {quantity}x {product.name} to cart',
            'cart': cart_serializer.data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='update')
    def update_quantity(self, request):
        """
        Update the quantity of an item in the cart.
        
        POST /crm-api/products/cart/update/
        Body: {
            "cart_item_id": 1,
            "quantity": 3
        }
        """
        cart_item_id = request.data.get('cart_item_id')
        quantity = request.data.get('quantity')

        if not cart_item_id or quantity is None:
            return Response(
                {'error': 'cart_item_id and quantity are required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            quantity = int(quantity)
            if quantity < 1:
                return Response(
                    {'error': 'Quantity must be at least 1'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid quantity value'},
                status=status.HTTP_400_BAD_REQUEST
            )

        cart = self._get_or_create_cart(request)

        try:
            cart_item = CartItem.objects.get(id=cart_item_id, cart=cart)
        except CartItem.DoesNotExist:
            return Response(
                {'error': 'Cart item not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Check stock availability
        if cart_item.product.stock_quantity < quantity:
            return Response(
                {'error': f'Only {cart_item.product.stock_quantity} items available in stock'},
                status=status.HTTP_400_BAD_REQUEST
            )

        cart_item.quantity = quantity
        cart_item.save()

        cart_serializer = CartSerializer(cart)
        return Response({
            'message': 'Cart updated successfully',
            'cart': cart_serializer.data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='remove')
    def remove_from_cart(self, request):
        """
        Remove an item from the cart.
        
        POST /crm-api/products/cart/remove/
        Body: {
            "cart_item_id": 1
        }
        """
        cart_item_id = request.data.get('cart_item_id')

        if not cart_item_id:
            return Response(
                {'error': 'cart_item_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        cart = self._get_or_create_cart(request)

        try:
            cart_item = CartItem.objects.get(id=cart_item_id, cart=cart)
            product_name = cart_item.product.name
            cart_item.delete()
        except CartItem.DoesNotExist:
            return Response(
                {'error': 'Cart item not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        cart_serializer = CartSerializer(cart)
        return Response({
            'message': f'Removed {product_name} from cart',
            'cart': cart_serializer.data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='clear')
    def clear_cart(self, request):
        """
        Clear all items from the cart.
        
        POST /crm-api/products/cart/clear/
        """
        cart = self._get_or_create_cart(request)
        cart.items.all().delete()

        cart_serializer = CartSerializer(cart)
        return Response({
            'message': 'Cart cleared successfully',
            'cart': cart_serializer.data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='apply-coupon')
    def apply_coupon(self, request):
        """
        Apply a discount coupon code to the current cart.

        POST /crm-api/products/cart/apply-coupon/
        Body: { "code": "SAVE10" }
        """
        code = (request.data.get('code') or '').strip()
        if not code:
            return Response({'error': 'Coupon code is required'}, status=status.HTTP_400_BAD_REQUEST)

        cart = self._get_or_create_cart(request)
        cart_items = list(cart.items.select_related('product', 'product__category'))
        if not cart_items:
            return Response({'error': 'Cart is empty'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            coupon = Coupon.objects.get(code__iexact=code)
        except Coupon.DoesNotExist:
            return Response({'error': 'Invalid coupon code'}, status=status.HTTP_404_NOT_FOUND)

        valid, message = coupon.is_valid()
        if not valid:
            return Response({'error': message}, status=status.HTTP_400_BAD_REQUEST)

        subtotal = sum(item.subtotal for item in cart_items)
        if subtotal < coupon.minimum_order_amount:
            return Response(
                {'error': f'This coupon requires a minimum order of {coupon.minimum_order_amount}.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # If the coupon is restricted to specific products/categories, only the
        # subtotal of matching items is eligible for the discount.
        applicable_product_ids = set(coupon.applicable_products.values_list('id', flat=True))
        applicable_category_ids = set(coupon.applicable_categories.values_list('id', flat=True))
        if applicable_product_ids or applicable_category_ids:
            eligible_subtotal = sum(
                item.subtotal for item in cart_items
                if item.product_id in applicable_product_ids or item.product.category_id in applicable_category_ids
            )
            if eligible_subtotal <= 0:
                return Response(
                    {'error': 'This coupon does not apply to any items in your cart.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            eligible_subtotal = subtotal

        cart.coupon = coupon
        cart.discount_amount = coupon.calculate_discount(eligible_subtotal)
        cart.save(update_fields=['coupon', 'discount_amount'])

        return Response({
            'message': f'Coupon "{coupon.code}" applied.',
            'cart': CartSerializer(cart).data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='remove-coupon')
    def remove_coupon(self, request):
        """
        Remove any coupon applied to the current cart.

        POST /crm-api/products/cart/remove-coupon/
        """
        cart = self._get_or_create_cart(request)
        cart.coupon = None
        cart.discount_amount = 0
        cart.save(update_fields=['coupon', 'discount_amount'])

        return Response({
            'message': 'Coupon removed.',
            'cart': CartSerializer(cart).data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='checkout')
    def checkout_cart(self, request):
        """
        Create an Order from the current session/user cart and clear the cart.

        POST /crm-api/products/cart/checkout/
        Body:
        {
          "full_name": "John Doe",
          "email": "john@example.com",
          "phone": "+263771234567",
          "address": "123 Main St",
          "city": "Harare",
          "notes": "Leave at gate"
        }

        Returns: { order_number, amount, currency }
        """
        from django.db import transaction
        from django.db.models import F
        from decimal import Decimal
        from customer_data.models import Order, OrderItem, CustomerProfile
        from conversations.models import Contact
        from .models import Product
        from .services import recalculate_cart_discount, check_coupon_customer_limit
        import uuid

        cart = self._get_or_create_cart(request)
        cart_items = list(cart.items.select_related('product'))
        if not cart_items:
            return Response({'error': 'Cart is empty'}, status=status.HTTP_400_BAD_REQUEST)

        full_name = request.data.get('full_name', '').strip()
        email = request.data.get('email', '').strip()
        phone = request.data.get('phone', '').strip()
        address = request.data.get('address', '').strip()
        city = request.data.get('city', '').strip()
        notes = request.data.get('notes', '').strip()

        # Basic validation
        if not full_name or not email or not phone or not address:
            return Response({'error': 'full_name, email, phone, and address are required'}, status=status.HTTP_400_BAD_REQUEST)

        # Normalize phone (remove spaces, ensure it's valid)
        phone_norm = phone.replace(' ', '').strip() if phone else ''
        if not phone_norm:
            return Response({'error': 'Phone number is required and cannot be empty'}, status=status.HTTP_400_BAD_REQUEST)

        # Derive currency from first item or default
        currency = cart_items[0].product.currency if cart_items and cart_items[0].product.currency else 'USD'

        # Calculate total
        subtotal = Decimal('0.00')
        for ci in cart_items:
            unit_price = Decimal(str(ci.product.price)) if ci.product.price else Decimal('0.00')
            subtotal += unit_price * ci.quantity

        # Build order notes with delivery details (coupon line, if any, is
        # appended once the discount is finalized inside the atomic block below).
        delivery_summary = f"Delivery to: {full_name}, {phone_norm}, {address}{', ' + city if city else ''}."
        if notes:
            delivery_summary += f" Notes: {notes}"

        # Create a customer contact/profile (or get existing)
        try:
            contact, _ = Contact.objects.get_or_create(
                whatsapp_id=phone_norm,
                defaults={'name': full_name}
            )
            customer_profile, _ = CustomerProfile.objects.get_or_create(contact=contact)
        except Exception as e:
            return Response({'error': f'Failed to create/update contact: {str(e)[:180]}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        # Update email and address on profile when provided
        updated_fields = []
        if email and not customer_profile.email:
            customer_profile.email = email
            updated_fields.append('email')
        if address and not customer_profile.address_line_1:
            customer_profile.address_line_1 = address
            updated_fields.append('address_line_1')
        if city and not customer_profile.city:
            customer_profile.city = city
            updated_fields.append('city')
        if full_name and not customer_profile.get_full_name():
            # Try split name
            parts = full_name.split(' ', 1)
            if parts and not customer_profile.first_name:
                customer_profile.first_name = parts[0]
                updated_fields.append('first_name')
            if len(parts) > 1 and not customer_profile.last_name:
                customer_profile.last_name = parts[1]
                updated_fields.append('last_name')
        if updated_fields:
            customer_profile.save(update_fields=updated_fields)

        # Generate unique order number
        order_num = None
        for _ in range(100):
            candidate = f"WA-{uuid.uuid4().hex[:6].upper()}"
            if not Order.objects.filter(order_number=candidate).exists():
                order_num = candidate
                break
        if not order_num:
            order_num = f"WA-{uuid.uuid4().hex[:8].upper()}"

        try:
            with transaction.atomic():
                # Re-validate stock at checkout time (not just at add-to-cart time)
                # and lock the Product rows so two concurrent checkouts of the same
                # last unit can't both succeed - add-to-cart only checks stock
                # opportunistically, leaving a TOCTOU gap until now.
                product_ids = [ci.product_id for ci in cart_items]
                locked_products = {
                    p.id: p for p in Product.objects.select_for_update().filter(id__in=product_ids)
                }
                insufficient = []
                for ci in cart_items:
                    product = locked_products.get(ci.product_id)
                    if not product or product.stock_quantity < ci.quantity:
                        available = product.stock_quantity if product else 0
                        insufficient.append(f"{ci.product.name} (requested {ci.quantity}, available {available})")
                if insufficient:
                    return Response(
                        {'error': f"Insufficient stock: {'; '.join(insufficient)}"},
                        status=status.HTTP_409_CONFLICT
                    )

                # Lock the coupon row (if any) so a concurrent checkout can't push
                # uses past max_uses between our validity check and the increment
                # below, and re-validate against live state - the cart's stored
                # coupon/discount_amount may be stale if the coupon changed (or
                # the cart contents changed) since it was applied.
                coupon_at_checkout = None
                if cart.coupon_id:
                    coupon_at_checkout = Coupon.objects.select_for_update().get(pk=cart.coupon_id)

                    valid, message = coupon_at_checkout.is_valid()
                    if not valid:
                        return Response(
                            {'error': f'Coupon no longer valid: {message} Please remove it and try again.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    allowed, limit_message = check_coupon_customer_limit(coupon_at_checkout, customer_profile)
                    if not allowed:
                        return Response({'error': limit_message}, status=status.HTTP_400_BAD_REQUEST)

                    if coupon_at_checkout.max_uses is not None and coupon_at_checkout.uses >= coupon_at_checkout.max_uses:
                        return Response(
                            {'error': 'This coupon has just reached its usage limit. Please remove it and try again.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )

                discount_amount = recalculate_cart_discount(coupon_at_checkout, cart_items, subtotal)
                total_amount = max(Decimal('0.00'), subtotal - discount_amount)
                if coupon_at_checkout and discount_amount > 0:
                    delivery_summary += f" Coupon applied: {coupon_at_checkout.code} (-{discount_amount} {currency})."

                # Create order with defensive null-safe assigned_agent
                order_data = {
                    'customer': customer_profile,
                    'name': f"Online Order for {full_name}",
                    'order_number': order_num,
                    'stage': Order.Stage.CLOSED_WON,
                    'payment_status': Order.PaymentStatus.PENDING,
                    'source': Order.Source.API,
                    'amount': total_amount,
                    'currency': currency,
                    'notes': delivery_summary,
                }
                # Only add assigned_agent if the profile has one
                if hasattr(customer_profile, 'assigned_agent') and customer_profile.assigned_agent:
                    order_data['assigned_agent'] = customer_profile.assigned_agent

                order = Order.objects.create(**order_data)

                order_items_to_create = []
                for ci in cart_items:
                    unit_price = Decimal(str(ci.product.price)) if ci.product.price else Decimal('0.00')
                    order_items_to_create.append(OrderItem(
                        order=order,
                        product=ci.product,
                        quantity=ci.quantity,
                        unit_price=unit_price,
                        total_amount=unit_price * ci.quantity
                    ))
                if order_items_to_create:
                    OrderItem.objects.bulk_create(order_items_to_create)

                # Decrement stock now that the order is committed.
                for ci in cart_items:
                    Product.objects.filter(pk=ci.product_id).update(stock_quantity=F('stock_quantity') - ci.quantity)

                # Record coupon redemption (row is already locked and re-validated
                # above, so this increment can't race past max_uses) and clear it
                # from the cart along with the items.
                if coupon_at_checkout:
                    Coupon.objects.filter(pk=coupon_at_checkout.pk).update(uses=F('uses') + 1)

                cart.items.all().delete()
                cart.coupon = None
                cart.discount_amount = 0
                cart.save(update_fields=['coupon', 'discount_amount'])

        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(f"[checkout_cart] Exception: {str(e)}\n{tb}")
            return Response({'error': f'Failed to create order: {str(e)[:180]}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({
            'success': True,
            'order_number': order.order_number,
            'amount': str(order.amount),
            'currency': order.currency
        }, status=status.HTTP_200_OK)


# ============================================================================
# Item Location Tracking ViewSets
# ============================================================================

class ItemTrackingViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for item location tracking operations.
    Provides endpoints for viewing and managing item locations.
    """
    queryset = SerializedItem.objects.select_related(
        'product', 'current_holder'
    ).prefetch_related('location_history')
    serializer_class = SerializedItemDetailSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    @action(detail=True, methods=['get'], url_path='location-history')
    def location_history(self, request, pk=None):
        """
        Get complete location history for an item.
        
        GET /crm-api/items/{id}/location-history/
        """
        item = self.get_object()
        history = ItemTrackingService.get_item_location_timeline(item)
        serializer = ItemLocationHistorySerializer(history, many=True)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], url_path='transfer')
    def transfer(self, request, pk=None):
        """
        Transfer item to new location.
        
        POST /crm-api/items/{id}/transfer/
        Body: {
            "to_location": "technician",
            "to_holder_id": 5,
            "reason": "repair",
            "notes": "Sent for screen replacement",
            "update_status": "in_repair"
        }
        """
        item = self.get_object()
        serializer = ItemTransferSerializer(data=request.data)
        
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        # Get validated data
        data = serializer.validated_data
        to_holder = None
        if data.get('to_holder_id'):
            to_holder = User.objects.get(id=data['to_holder_id'])
        
        # Get related objects if provided
        related_order = None
        related_warranty_claim = None
        related_job_card = None
        
        if data.get('related_order_id'):
            from customer_data.models import Order
            related_order = Order.objects.get(id=data['related_order_id'])
        
        if data.get('related_warranty_claim_id'):
            from warranty.models import WarrantyClaim
            related_warranty_claim = WarrantyClaim.objects.get(id=data['related_warranty_claim_id'])
        
        if data.get('related_job_card_id'):
            from customer_data.models import JobCard
            related_job_card = JobCard.objects.get(job_card_number=data['related_job_card_id'])
        
        # Perform transfer
        history = ItemTrackingService.transfer_item(
            item=item,
            to_location=data['to_location'],
            to_holder=to_holder,
            reason=data['reason'],
            notes=data.get('notes', ''),
            related_order=related_order,
            related_warranty_claim=related_warranty_claim,
            related_job_card=related_job_card,
            transferred_by=request.user,
            update_status=data.get('update_status')
        )
        
        return Response(
            ItemLocationHistorySerializer(history).data,
            status=status.HTTP_201_CREATED
        )
    
    @action(detail=False, methods=['get'], url_path='by-location/(?P<location>[^/.]+)')
    def by_location(self, request, location=None):
        """
        Get all items at a specific location.
        
        GET /crm-api/items/by-location/warehouse/
        GET /crm-api/items/by-location/technician/?holder_id=5
        """
        holder_id = request.query_params.get('holder_id')
        holder = User.objects.get(id=holder_id) if holder_id else None
        
        items = ItemTrackingService.get_items_by_location(location, holder)
        
        # Paginate results
        page = self.paginate_queryset(items)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = self.get_serializer(items, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='needing-attention')
    def needing_attention(self, request):
        """
        Get items that need attention (awaiting collection, parts, etc.)
        
        GET /crm-api/items/needing-attention/
        """
        items = ItemTrackingService.get_items_needing_attention()
        serializer = ItemsNeedingAttentionSerializer(items)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='statistics')
    def statistics(self, request):
        """
        Get statistics about item locations and statuses.
        
        GET /crm-api/items/statistics/
        """
        stats = ItemTrackingService.get_item_statistics()
        serializer = ItemLocationStatsSerializer(stats)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], url_path='checkout')
    def checkout(self, request, pk=None):
        """
        Checkout an item and mark it as in transit.
        Optionally link to an order for fulfillment tracking.
        
        POST /crm-api/items/{id}/checkout/
        Body: {
            "destination_location": "warehouse|customer|technician|manufacturer|retail|outsourced|disposed",
            "notes": "Optional notes",
            "order_item_id": 123  // Optional: Link to OrderItem for fulfillment
        }
        
        If order_item_id is provided:
        - Validates that product SKU matches the ordered product
        - Links the physical item to the order line item
        - Updates fulfillment tracking (units_assigned counter)
        - Returns validation error if SKU mismatch
        """
        item = self.get_object()
        destination = request.data.get('destination_location')
        if not destination:
            return Response({'error': 'destination_location is required'}, status=status.HTTP_400_BAD_REQUEST)
        if destination not in SerializedItem.Location.values:
            return Response({'error': 'Invalid destination_location'}, status=status.HTTP_400_BAD_REQUEST)
        
        order_item_id = request.data.get('order_item_id')
        
        try:
            history = ItemTrackingService.checkout_item(
                item=item,
                destination_location=destination,
                transferred_by=request.user,
                notes=request.data.get('notes', ''),
                order_item_id=order_item_id
            )
            
            # Include fulfillment info in response if order linked
            response_data = ItemLocationHistorySerializer(history).data
            if order_item_id and item.order_item:
                response_data['fulfillment'] = {
                    'order_number': item.order_item.order.order_number,
                    'product_name': item.order_item.product.name,
                    'units_assigned': item.order_item.units_assigned,
                    'quantity_ordered': item.order_item.quantity,
                    'is_fully_assigned': item.order_item.is_fully_assigned
                }
            
            return Response(response_data, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=True, methods=['post'], url_path='checkin')
    def checkin(self, request, pk=None):
        """
        Check an item into its destination location from in transit.
        
        POST /crm-api/items/{id}/checkin/
        Body: {
            "new_location": "warehouse|customer|technician|manufacturer|retail|outsourced|disposed",
            "notes": "Optional notes"
        }
        """
        item = self.get_object()
        new_location = request.data.get('new_location')
        if not new_location:
            return Response({'error': 'new_location is required'}, status=status.HTTP_400_BAD_REQUEST)
        if new_location not in SerializedItem.Location.values:
            return Response({'error': 'Invalid new_location'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            history = ItemTrackingService.checkin_item(
                item=item,
                new_location=new_location,
                transferred_by=request.user,
                notes=request.data.get('notes', '')
            )
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ItemLocationHistorySerializer(history).data, status=status.HTTP_200_OK)
    
    @action(detail=True, methods=['post'], url_path='mark-sold')
    def mark_sold(self, request, pk=None):
        """
        Mark item as sold and transfer to customer.
        
        POST /crm-api/items/{id}/mark-sold/
        Body: {
            "order_id": "uuid",
            "customer_holder_id": 123,
            "notes": "Delivered to customer"
        }
        """
        item = self.get_object()
        
        from customer_data.models import Order
        order_id = request.data.get('order_id')
        if not order_id:
            return Response(
                {'error': 'order_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        order = get_object_or_404(Order, id=order_id)
        customer_holder_id = request.data.get('customer_holder_id')
        customer_holder = User.objects.get(id=customer_holder_id) if customer_holder_id else None
        
        history = ItemTrackingService.mark_item_sold(
            item=item,
            order=order,
            customer_holder=customer_holder,
            transferred_by=request.user,
            notes=request.data.get('notes', '')
        )
        
        return Response(
            ItemLocationHistorySerializer(history).data,
            status=status.HTTP_200_OK
        )
    
    @action(detail=True, methods=['post'], url_path='assign-technician')
    def assign_technician(self, request, pk=None):
        """
        Assign item to a technician for service/repair.
        
        POST /crm-api/items/{id}/assign-technician/
        Body: {
            "technician_id": 5,
            "job_card_number": "JC-001",
            "notes": "Screen replacement needed"
        }
        """
        item = self.get_object()
        
        technician_id = request.data.get('technician_id')
        if not technician_id:
            return Response(
                {'error': 'technician_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        technician = get_object_or_404(User, id=technician_id)
        
        job_card = None
        if request.data.get('job_card_number'):
            from customer_data.models import JobCard
            job_card = JobCard.objects.get(job_card_number=request.data['job_card_number'])
        
        history = ItemTrackingService.assign_to_technician(
            item=item,
            technician=technician,
            job_card=job_card,
            notes=request.data.get('notes', ''),
            transferred_by=request.user
        )
        
        return Response(
            ItemLocationHistorySerializer(history).data,
            status=status.HTTP_200_OK
        )
    
    @action(detail=True, methods=['post'], url_path='mark-outsourced')
    def mark_outsourced(self, request, pk=None):
        """
        Mark item as outsourced to third-party service provider.
        
        POST /crm-api/items/{id}/mark-outsourced/
        Body: {
            "holder_id": 10,
            "job_card_number": "JC-001",
            "notes": "Sent to XYZ Repairs"
        }
        """
        item = self.get_object()
        
        holder_id = request.data.get('holder_id')
        if not holder_id:
            return Response(
                {'error': 'holder_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        holder = get_object_or_404(User, id=holder_id)
        
        job_card = None
        if request.data.get('job_card_number'):
            from customer_data.models import JobCard
            job_card = JobCard.objects.get(job_card_number=request.data['job_card_number'])
        
        history = ItemTrackingService.mark_item_outsourced(
            item=item,
            holder=holder,
            job_card=job_card,
            notes=request.data.get('notes', ''),
            transferred_by=request.user
        )
        
        return Response(
            ItemLocationHistorySerializer(history).data,
            status=status.HTTP_200_OK
        )
    
    @action(detail=True, methods=['post'], url_path='return-to-warehouse')
    def return_to_warehouse(self, request, pk=None):
        """
        Return item to warehouse.
        
        POST /crm-api/items/{id}/return-to-warehouse/
        Body: {
            "job_card_number": "JC-001",
            "notes": "Repair completed",
            "mark_as_stock": true
        }
        """
        item = self.get_object()
        
        job_card = None
        if request.data.get('job_card_number'):
            from customer_data.models import JobCard
            job_card = JobCard.objects.get(job_card_number=request.data['job_card_number'])
        
        history = ItemTrackingService.return_to_warehouse(
            item=item,
            job_card=job_card,
            notes=request.data.get('notes', ''),
            transferred_by=request.user,
            mark_as_stock=request.data.get('mark_as_stock', True)
        )
        
        return Response(
            ItemLocationHistorySerializer(history).data,
            status=status.HTTP_200_OK
        )

# ============================================================================
# Retailer Branch Portal ViewSet (for branch operations)
# ============================================================================

class RetailerBranchPortalViewSet(viewsets.ViewSet):
    """
    ViewSet for retailer BRANCH portal operations.
    Branches (not retailers) perform check-in/checkout and serial number management.
    Retailers can only manage branches, not perform these operations directly.
    """
    permission_classes = [IsRetailerBranchOrAdmin]

    def _get_branch(self, request):
        """Get the retailer branch profile for the current user."""
        if hasattr(request.user, "retailer_branch_profile"):
            return request.user.retailer_branch_profile
        return None

    @action(detail=False, methods=["get"], url_path="dashboard")
    def dashboard(self, request):
        """
        Get branch dashboard statistics.
        
        GET /crm-api/products/retailer-branch/dashboard/
        """
        user = request.user
        branch = self._get_branch(request)
        
        # Get items held by this branch (at retail location)
        branch_items = SerializedItem.objects.filter(
            current_holder=user,
            current_location=SerializedItem.Location.RETAIL
        ).select_related("product")
        
        # Count items by status
        items_in_stock = branch_items.filter(status=SerializedItem.Status.IN_STOCK).count()
        items_sold = SerializedItem.objects.filter(
            location_history__transferred_by=user,
            location_history__transfer_reason=ItemLocationHistory.TransferReason.SALE
        ).distinct().count()
        items_in_transit = branch_items.filter(status=SerializedItem.Status.IN_TRANSIT).count()
        
        # Get recent checkout history (last 10)
        recent_checkout_ids = ItemLocationHistory.objects.filter(
            transferred_by=user,
            transfer_reason=ItemLocationHistory.TransferReason.SALE
        ).values_list("serialized_item_id", flat=True).order_by("-timestamp")[:10]
        
        recent_checkouts = SerializedItem.objects.filter(
            id__in=list(recent_checkout_ids)
        ).select_related("product")
        
        # Get recent checkin history (last 10)
        recent_checkin_ids = ItemLocationHistory.objects.filter(
            to_holder=user,
            to_location=SerializedItem.Location.RETAIL
        ).values_list("serialized_item_id", flat=True).order_by("-timestamp")[:10]
        
        recent_checkins = SerializedItem.objects.filter(
            id__in=list(recent_checkin_ids)
        ).select_related("product")
        
        stats = {
            "branch_name": branch.branch_name if branch else None,
            "retailer_name": branch.retailer.company_name if branch else None,
            "total_items": branch_items.count(),
            "items_in_stock": items_in_stock,
            "items_sold": items_sold,
            "items_in_transit": items_in_transit,
            "recent_checkouts": RetailerInventoryItemSerializer(recent_checkouts, many=True).data,
            "recent_checkins": RetailerInventoryItemSerializer(recent_checkins, many=True).data,
        }
        
        return Response(stats)

    @action(detail=False, methods=["get"], url_path="inventory")
    def inventory(self, request):
        """
        Get branch inventory (items at this branch location).
        
        GET /crm-api/products/retailer-branch/inventory/
        """
        user = request.user
        
        # Get items held by this branch
        items = SerializedItem.objects.filter(
            current_holder=user,
            current_location=SerializedItem.Location.RETAIL
        ).select_related("product").order_by("-updated_at")
        
        serializer = RetailerInventoryItemSerializer(items, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["post"], url_path="checkout")
    def checkout_item(self, request):
        """
        Checkout an item (send to customer).
        
        POST /crm-api/products/retailer-branch/checkout/
        Body: {
            "serial_number": "SN12345",
            "customer_name": "John Doe",
            "customer_phone": "+1234567890",
            "notes": "Delivered on site"
        }
        """
        serializer = RetailerItemCheckoutSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        serial_number = serializer.validated_data["serial_number"]
        customer_name = serializer.validated_data["customer_name"]
        customer_phone = serializer.validated_data.get("customer_phone", "")
        notes = serializer.validated_data.get("notes", "")
        
        # Find the item by serial number or barcode
        try:
            item = SerializedItem.objects.select_related("product").get(
                Q(serial_number=serial_number) | Q(barcode=serial_number)
            )
        except SerializedItem.DoesNotExist:
            return Response(
                {"error": f"No item found with serial number or barcode: {serial_number}"},
                status=status.HTTP_404_NOT_FOUND
            )
        except SerializedItem.MultipleObjectsReturned:
            return Response(
                {"error": "Multiple items found. Please use a unique identifier."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check if item is at this branch location
        if item.current_holder != request.user or item.current_location != SerializedItem.Location.RETAIL:
            return Response(
                {"error": "This item is not currently in your branch inventory."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Transfer item to customer
        branch = self._get_branch(request)
        checkout_notes = f"Sold to: {customer_name}"
        if customer_phone:
            checkout_notes += f" (Phone: {customer_phone})"
        if branch:
            checkout_notes += f" | Branch: {branch.branch_name}"
        if notes:
            checkout_notes += f". {notes}"
        
        history = ItemTrackingService.transfer_item(
            item=item,
            to_location=SerializedItem.Location.CUSTOMER,
            to_holder=None,  # Customer is not a system user
            reason=ItemLocationHistory.TransferReason.SALE,
            notes=checkout_notes,
            transferred_by=request.user,
            update_status=SerializedItem.Status.SOLD
        )
        
        return Response({
            "message": f"Item {item.serial_number} checked out successfully.",
            "item": RetailerInventoryItemSerializer(item).data,
            "history": ItemLocationHistorySerializer(history).data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="checkin")
    def checkin_item(self, request):
        """
        Check-in an item (receive from warehouse or return).
        
        POST /crm-api/products/retailer-branch/checkin/
        Body: {
            "serial_number": "SN12345",
            "notes": "Received from main warehouse"
        }
        """
        serializer = RetailerItemCheckinSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        serial_number = serializer.validated_data["serial_number"]
        notes = serializer.validated_data.get("notes", "")
        
        # Find the item by serial number or barcode
        try:
            item = SerializedItem.objects.select_related("product").get(
                Q(serial_number=serial_number) | Q(barcode=serial_number)
            )
        except SerializedItem.DoesNotExist:
            return Response(
                {"error": f"No item found with serial number or barcode: {serial_number}"},
                status=status.HTTP_404_NOT_FOUND
            )
        except SerializedItem.MultipleObjectsReturned:
            return Response(
                {"error": "Multiple items found. Please use a unique identifier."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Transfer item to branch location
        branch = self._get_branch(request)
        checkin_notes = f"Checked in by branch"
        if branch:
            checkin_notes += f": {branch.branch_name}"
        if notes:
            checkin_notes += f". {notes}"
        
        history = ItemTrackingService.transfer_item(
            item=item,
            to_location=SerializedItem.Location.RETAIL,
            to_holder=request.user,
            reason=ItemLocationHistory.TransferReason.STOCK_RECEIPT,
            notes=checkin_notes.strip(),
            transferred_by=request.user,
            update_status=SerializedItem.Status.IN_STOCK
        )
        
        return Response({
            "message": f"Item {item.serial_number} checked in successfully.",
            "item": RetailerInventoryItemSerializer(item).data,
            "history": ItemLocationHistorySerializer(history).data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="add-serial-number")
    def add_serial_number(self, request):
        """
        Add a new serial number to a product (create a serialized item).
        
        POST /crm-api/products/retailer-branch/add-serial-number/
        Body: {
            "product_id": 123,
            "serial_number": "SN12345",
            "barcode": "123456789"
        }
        """
        serializer = RetailerAddSerialNumberSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        product_id = serializer.validated_data["product_id"]
        serial_number = serializer.validated_data["serial_number"]
        barcode = serializer.validated_data.get("barcode") or None
        
        # Get the product
        product = get_object_or_404(Product, id=product_id)
        
        # Create the serialized item at branch location
        branch = self._get_branch(request)
        branch_info = f" at branch {branch.branch_name}" if branch else ""
        item = SerializedItem.objects.create(
            product=product,
            serial_number=serial_number,
            barcode=barcode,
            status=SerializedItem.Status.IN_STOCK,
            current_location=SerializedItem.Location.RETAIL,
            current_holder=request.user,
            location_notes=f"Added by branch{branch_info}: {request.user.get_full_name() or request.user.username}"
        )
        
        # Create initial location history
        ItemLocationHistory.objects.create(
            serialized_item=item,
            from_location=None,
            to_location=SerializedItem.Location.RETAIL,
            to_holder=request.user,
            transfer_reason=ItemLocationHistory.TransferReason.STOCK_RECEIPT,
            notes=f"Initial stock entry by branch{branch_info}",
            transferred_by=request.user
        )
        
        return Response({
            "message": f"Serial number {serial_number} added successfully.",
            "item": RetailerInventoryItemSerializer(item).data
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], url_path="scan/(?P<identifier>[^/.]+)")
    def scan_item(self, request, identifier=None):
        """
        Scan an item by serial number or barcode.
        
        GET /crm-api/products/retailer-branch/scan/{identifier}/
        """
        if not identifier:
            return Response(
                {"error": "Identifier (serial number or barcode) is required"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Find the item by serial number or barcode
        try:
            item = SerializedItem.objects.select_related("product", "current_holder").get(
                Q(serial_number=identifier) | Q(barcode=identifier)
            )
        except SerializedItem.DoesNotExist:
            # Also try to find by product barcode/SKU
            try:
                product = Product.objects.get(Q(barcode=identifier) | Q(sku=identifier))
                return Response({
                    "found": True,
                    "type": "product",
                    "data": ProductSerializer(product).data,
                    "message": f"Product found: {product.name}. No specific serialized item."
                })
            except Product.DoesNotExist:
                return Response(
                    {"found": False, "message": f"No item found with identifier: {identifier}"},
                    status=status.HTTP_404_NOT_FOUND
                )
        except SerializedItem.MultipleObjectsReturned:
            return Response(
                {"error": "Multiple items found. Please use a unique identifier."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check if item is in this branch's inventory
        is_in_inventory = (
            item.current_holder == request.user and 
            item.current_location == SerializedItem.Location.RETAIL
        )
        
        return Response({
            "found": True,
            "type": "serialized_item",
            "is_in_inventory": is_in_inventory,
            "data": SerializedItemDetailSerializer(item).data,
            "message": f"Item found: {item.product.name} (SN: {item.serial_number})"
        })

    @action(detail=False, methods=["get"], url_path="history")
    def transaction_history(self, request):
        """
        Get transaction history for this branch.
        
        GET /crm-api/products/retailer-branch/history/
        """
        user = request.user
        
        # Get all location history where this branch was involved
        history = ItemLocationHistory.objects.filter(
            Q(transferred_by=user) | Q(from_holder=user) | Q(to_holder=user)
        ).select_related(
            "serialized_item", 
            "serialized_item__product",
            "from_holder",
            "to_holder",
            "transferred_by"
        ).order_by("-timestamp")[:50]
        
        serializer = ItemLocationHistorySerializer(history, many=True)
        return Response(serializer.data)

    # ========================================================================
    # Order-Based Dispatch Endpoints
    # ========================================================================

    @action(detail=False, methods=["get"], url_path="order/verify/(?P<order_number>[^/.]+)")
    def verify_order(self, request, order_number=None):
        """
        Verify an order exists and is eligible for dispatch.
        
        GET /crm-api/products/retailer-branch/order/verify/{order_number}/
        
        Returns order details including items to be dispatched and their fulfillment status.
        """
        from customer_data.models import Order
        
        if not order_number:
            return Response(
                {"error": "Order number is required"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Try to find the order
        try:
            order = Order.objects.prefetch_related(
                "items", "items__product"
            ).select_related("customer").get(order_number=order_number)
        except Order.DoesNotExist:
            return Response(
                {"error": f"Order with number '{order_number}' not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Serialize the order with dispatch info
        serializer = OrderDispatchSerializer(order)
        return Response(serializer.data)

    @action(detail=False, methods=["post"], url_path="order/dispatch-item")
    def dispatch_item(self, request):
        """
        Dispatch a single item for an order.
        
        POST /crm-api/products/retailer-branch/order/dispatch-item/
        Body: {
            "order_number": "ORD-12345",
            "serial_number": "SN12345",  // Can be serial number or barcode
            "order_item_id": 123,  // Optional - auto-matched if not provided
            "notes": "Packed and ready"
        }
        
        This endpoint:
        1. Validates the order exists and is eligible for dispatch
        2. Finds the serialized item by serial number or barcode
        3. Validates the product matches an order line item (or matches specific order_item_id)
        4. Links the SerializedItem to the OrderItem
        5. Updates fulfillment tracking (units_assigned)
        6. Records the dispatch in ItemLocationHistory
        7. Returns dispatch confirmation with timestamp
        """
        from customer_data.models import Order, OrderItem
        
        serializer = OrderItemScanSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        order_number = serializer.validated_data["order_number"]
        serial_number = serializer.validated_data["serial_number"]
        order_item_id = serializer.validated_data.get("order_item_id")
        notes = serializer.validated_data.get("notes", "")
        
        # 1. Find the order
        try:
            order = Order.objects.prefetch_related(
                "items", "items__product"
            ).get(order_number=order_number)
        except Order.DoesNotExist:
            return Response(
                {"error": f"Order with number '{order_number}' not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # 2. Check if order is eligible for dispatch
        if order.stage != "closed_won":
            return Response(
                {"error": f"Order is not ready for dispatch. Current stage: {order.get_stage_display()}"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if order.payment_status not in ["paid", "partially_paid"]:
            return Response(
                {"error": f"Order payment not confirmed. Status: {order.get_payment_status_display()}"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # 3. Find the serialized item
        try:
            item = SerializedItem.objects.select_related("product").get(
                Q(serial_number=serial_number) | Q(barcode=serial_number)
            )
        except SerializedItem.DoesNotExist:
            return Response(
                {"error": f"No item found with serial number or barcode: {serial_number}"},
                status=status.HTTP_404_NOT_FOUND
            )
        except SerializedItem.MultipleObjectsReturned:
            return Response(
                {"error": "Multiple items found. Please use a unique identifier."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # 4. Check if item is already assigned to an order
        if item.order_item is not None:
            return Response(
                {"error": f"This item is already assigned to order {item.order_item.order.order_number}"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # 5. Find the matching order item (or use provided order_item_id)
        if order_item_id:
            try:
                target_order_item = OrderItem.objects.get(id=order_item_id, order=order)
            except OrderItem.DoesNotExist:
                return Response(
                    {"error": f"Order item {order_item_id} not found in this order"},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            # Validate SKU match
            if item.product.sku != target_order_item.product.sku:
                return Response(
                    {"error": f"Product SKU mismatch! Expected: {target_order_item.product.sku} "
                             f"({target_order_item.product.name}), but scanned: {item.product.sku} "
                             f"({item.product.name})"},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            # Auto-match: find an order item with matching product that is not fully assigned
            matching_items = order.items.filter(
                product=item.product,
                is_fully_assigned=False
            )
            
            if not matching_items.exists():
                # Check if product exists in order but is fully assigned
                all_matching = order.items.filter(product=item.product)
                if all_matching.exists():
                    return Response(
                        {"error": f"All units of {item.product.name} for this order have been dispatched"},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                else:
                    return Response(
                        {"error": f"Product {item.product.name} (SKU: {item.product.sku}) is not part of this order"},
                        status=status.HTTP_400_BAD_REQUEST
                    )
            
            target_order_item = matching_items.first()
        
        # 6. Check if order item is already fully assigned
        if target_order_item.is_fully_assigned:
            return Response(
                {"error": f"All {target_order_item.quantity} units of {target_order_item.product.name} "
                         f"have already been dispatched for this order"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # 7. Perform the dispatch - link item to order and update fulfillment
        branch = self._get_branch(request)
        dispatch_notes = f"Dispatched for Order #{order_number}"
        if branch:
            dispatch_notes += f" by branch {branch.branch_name}"
        if notes:
            dispatch_notes += f". {notes}"
        
        # Link item to order item
        item.order_item = target_order_item
        
        # Update fulfillment tracking
        target_order_item.units_assigned += 1
        if target_order_item.units_assigned >= target_order_item.quantity:
            target_order_item.is_fully_assigned = True
        target_order_item.save(update_fields=["units_assigned", "is_fully_assigned"])
        
        # Transfer item (mark as in transit/sold)
        history = ItemTrackingService.transfer_item(
            item=item,
            to_location=SerializedItem.Location.CUSTOMER,
            to_holder=None,  # Customer is not a system user
            reason=ItemLocationHistory.TransferReason.SALE,
            notes=dispatch_notes,
            related_order=order,
            transferred_by=request.user,
            update_status=SerializedItem.Status.SOLD
        )
        
        # Save item with order_item link
        item.save(update_fields=["order_item"])
        
        # 8. Return dispatch confirmation
        return Response({
            "success": True,
            "message": f"Item {item.serial_number} dispatched for order {order_number}",
            "item": {
                "item_id": item.id,
                "serial_number": item.serial_number,
                "barcode": item.barcode,
                "product_name": item.product.name,
                "order_item_id": target_order_item.id,
                "units_assigned": target_order_item.units_assigned,
                "quantity_ordered": target_order_item.quantity,
                "is_fully_assigned": target_order_item.is_fully_assigned,
                "dispatch_timestamp": history.timestamp.isoformat()
            },
            "order_fulfillment": {
                "order_number": order.order_number,
                "items_remaining": sum(
                    1 for oi in order.items.all() 
                    if not oi.is_fully_assigned
                ),
                "total_items": order.items.count(),
                "all_dispatched": all(oi.is_fully_assigned for oi in order.items.all())
            }
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="order/(?P<order_number>[^/.]+)/dispatch-status")
    def order_dispatch_status(self, request, order_number=None):
        """
        Get dispatch status for an order - shows which items have been dispatched.
        
        GET /crm-api/products/retailer-branch/order/{order_number}/dispatch-status/
        """
        from customer_data.models import Order
        
        if not order_number:
            return Response(
                {"error": "Order number is required"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            order = Order.objects.prefetch_related(
                "items", "items__product", "items__assigned_items"
            ).get(order_number=order_number)
        except Order.DoesNotExist:
            return Response(
                {"error": f"Order with number '{order_number}' not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Build dispatch status for each order item
        items_status = []
        for order_item in order.items.all():
            dispatched_items = []
            for serial_item in order_item.assigned_items.select_related("product"):
                # Get the dispatch history entry for this item
                dispatch_history = serial_item.location_history.filter(
                    related_order=order
                ).order_by("-timestamp").first()
                
                dispatched_items.append({
                    "serial_number": serial_item.serial_number,
                    "barcode": serial_item.barcode,
                    "status": serial_item.status,
                    "status_display": serial_item.get_status_display(),
                    "dispatched_at": dispatch_history.timestamp.isoformat() if dispatch_history else None,
                    "dispatched_by": (
                        dispatch_history.transferred_by.get_full_name() or 
                        dispatch_history.transferred_by.username
                    ) if dispatch_history and dispatch_history.transferred_by else None
                })
            
            items_status.append({
                "order_item_id": order_item.id,
                "product_name": order_item.product.name,
                "product_sku": order_item.product.sku,
                "quantity": order_item.quantity,
                "units_assigned": order_item.units_assigned,
                "is_fully_assigned": order_item.is_fully_assigned,
                "remaining": order_item.quantity - order_item.units_assigned,
                "dispatched_items": dispatched_items
            })
        
        return Response({
            "order_number": order.order_number,
            "order_id": str(order.id),
            "customer_name": (
                order.customer.get_full_name() if order.customer else None
            ),
            "stage": order.stage,
            "stage_display": order.get_stage_display(),
            "payment_status": order.payment_status,
            "payment_status_display": order.get_payment_status_display(),
            "items": items_status,
            "total_items": order.items.count(),
            "items_fully_dispatched": sum(1 for oi in order.items.all() if oi.is_fully_assigned),
            "all_dispatched": all(oi.is_fully_assigned for oi in order.items.all())
        })


# ============================================================================
# Legacy Retailer Portal ViewSet (deprecated - use RetailerBranchPortalViewSet)
# ============================================================================

class RetailerPortalViewSet(viewsets.ViewSet):
    """
    DEPRECATED: This ViewSet is kept for backward compatibility.
    New implementations should use RetailerBranchPortalViewSet.
    
    Retailers should manage branches via /crm-api/users/retailers/me/branches/
    Branches perform check-in/checkout via /crm-api/products/retailer-branch/
    """
    permission_classes = [IsRetailerOrAdmin]

    def _get_retailer(self, request):
        """Get the retailer profile for the current user."""
        if hasattr(request.user, "retailer_profile"):
            return request.user.retailer_profile
        return None

    @action(detail=False, methods=["get"], url_path="dashboard")
    def dashboard(self, request):
        """
        Get retailer dashboard statistics.
        NOTE: This is for the parent retailer account - shows aggregate data across all branches.
        """
        retailer = self._get_retailer(request)
        
        if retailer:
            # Get all branch users for this retailer
            branch_users = [b.user for b in retailer.branches.filter(is_active=True)]
            
            # Aggregate stats across all branches
            total_items = SerializedItem.objects.filter(
                current_holder__in=branch_users,
                current_location=SerializedItem.Location.RETAIL
            ).count()
            
            items_sold = SerializedItem.objects.filter(
                location_history__transferred_by__in=branch_users,
                location_history__transfer_reason=ItemLocationHistory.TransferReason.SALE
            ).distinct().count()
            
            return Response({
                "company_name": retailer.company_name,
                "total_branches": retailer.branches.count(),
                "active_branches": retailer.branches.filter(is_active=True).count(),
                "total_items_across_branches": total_items,
                "total_items_sold": items_sold,
                "message": "Use individual branch accounts for check-in/checkout operations."
            })
        
        return Response({
            "error": "You must be a retailer to access this endpoint.",
            "message": "If you are a branch, use /crm-api/products/retailer-branch/dashboard/"
        }, status=status.HTTP_403_FORBIDDEN)

    @action(detail=False, methods=["get"], url_path="inventory")
    def inventory(self, request):
        """Deprecated - branches should use their own endpoint."""
        return Response({
            "error": "Retailers cannot view inventory directly.",
            "message": "Individual branches should access /crm-api/products/retailer-branch/inventory/"
        }, status=status.HTTP_403_FORBIDDEN)

    @action(detail=False, methods=["post"], url_path="checkout")
    def checkout_item(self, request):
        """Deprecated - only branches can checkout items."""
        return Response({
            "error": "Retailers cannot checkout items directly.",
            "message": "Individual branches should access /crm-api/products/retailer-branch/checkout/"
        }, status=status.HTTP_403_FORBIDDEN)

    @action(detail=False, methods=["post"], url_path="checkin")
    def checkin_item(self, request):
        """Deprecated - only branches can checkin items."""
        return Response({
            "error": "Retailers cannot checkin items directly.",
            "message": "Individual branches should access /crm-api/products/retailer-branch/checkin/"
        }, status=status.HTTP_403_FORBIDDEN)

    @action(detail=False, methods=["post"], url_path="add-serial-number")
    def add_serial_number(self, request):
        """Deprecated - only branches can add serial numbers."""
        return Response({
            "error": "Retailers cannot add serial numbers directly.",
            "message": "Individual branches should access /crm-api/products/retailer-branch/add-serial-number/"
        }, status=status.HTTP_403_FORBIDDEN)

    @action(detail=False, methods=["get"], url_path="scan/(?P<identifier>[^/.]+)")
    def scan_item(self, request, identifier=None):
        """Deprecated - only branches can scan items."""
        return Response({
            "error": "Retailers cannot scan items directly.",
            "message": "Individual branches should access /crm-api/products/retailer-branch/scan/{identifier}/"
        }, status=status.HTTP_403_FORBIDDEN)

    @action(detail=False, methods=["get"], url_path="history")
    def transaction_history(self, request):
        """Deprecated - only branches can view their history."""
        return Response({
            "error": "Retailers cannot view transaction history directly.",
            "message": "Individual branches should access /crm-api/products/retailer-branch/history/"
        }, status=status.HTTP_403_FORBIDDEN)

class ItemLocationHistoryViewSet(viewsets.ModelViewSet):
    """
    ViewSet for viewing and managing item location history records.
    Provides paginated list of all check-in/check-out transactions.
    """
    queryset = ItemLocationHistory.objects.select_related(
        'serialized_item',
        'serialized_item__product',
        'from_holder',
        'to_holder'
    ).order_by('-timestamp')
    serializer_class = ItemLocationHistorySerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None  # Use DRF default pagination from settings
    
    def get_queryset(self):
        """Filter queryset based on optional query parameters."""
        queryset = super().get_queryset()
        
        # Filter by date range if provided
        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')
        
        if date_from:
            queryset = queryset.filter(timestamp__gte=date_from)
        if date_to:
            queryset = queryset.filter(timestamp__lte=date_to)
        
        # Filter by location if provided
        location = self.request.query_params.get('location')
        if location:
            queryset = queryset.filter(to_location=location)
        
        # Filter by transfer reason if provided
        reason = self.request.query_params.get('reason')
        if reason:
            queryset = queryset.filter(transfer_reason=reason)
        
        # Search by serial number or barcode
        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(serialized_item__serial_number__icontains=search) |
                Q(serialized_item__barcode__icontains=search) |
                Q(serialized_item__product__name__icontains=search)
            )
        
        return queryset
    
    def perform_destroy(self, instance):
        """Delete an item location history record."""
        instance.delete()

# Zoho Inventory Sync Views

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.shortcuts import redirect
from django.http import HttpRequest, HttpResponse


@staff_member_required
def trigger_sync_view(request: HttpRequest) -> HttpResponse:
    """
    Admin view to trigger Zoho Inventory product sync.
    
    This view triggers a Celery task to sync products from Zoho Inventory
    and redirects back to the product list with a success message.
    
    Args:
        request: HttpRequest object
        
    Returns:
        HttpResponse redirecting to admin product list
    """
    from .tasks import task_sync_zoho_products
    
    try:
        # Trigger the Celery task asynchronously
        task = task_sync_zoho_products.delay()
        
        messages.success(
            request,
            f'Zoho product sync has been initiated. Task ID: {task.id}. '
            'Products will be synced in the background. Check logs for progress.'
        )
    except Exception as e:
        messages.error(
            request,
            f'Failed to initiate Zoho sync: {str(e)}'
        )
    
    # Redirect back to the product list in admin
    return redirect('admin:products_and_services_product_changelist')


# Compatibility Checking Views

class CompatibilityViewSet(viewsets.ViewSet):
    """
    ViewSet for checking product compatibility.
    Provides endpoints to validate compatibility rules for solar packages.
    """
    permission_classes = [permissions.AllowAny]
    
    @action(detail=False, methods=['post'], url_path='check-products')
    def check_products(self, request):
        """
        Check compatibility between two products.
        
        POST /crm-api/products/compatibility/check-products/
        {
            "product_a_id": 1,
            "product_b_id": 2
        }
        """
        from .serializers import CompatibilityCheckSerializer
        from .services import CompatibilityValidationService
        
        serializer = CompatibilityCheckSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        product_a = serializer.validated_data['product_a']
        product_b = serializer.validated_data['product_b']
        
        result = CompatibilityValidationService.check_product_compatibility(
            product_a, product_b
        )
        
        return Response({
            'product_a': {
                'id': product_a.id,
                'name': product_a.name,
                'sku': product_a.sku
            },
            'product_b': {
                'id': product_b.id,
                'name': product_b.name,
                'sku': product_b.sku
            },
            'compatible': result['compatible'],
            'reason': result['reason'],
            'has_rule': result['rule'] is not None,
            'warning': result.get('warning', False)
        }, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['post'], url_path='validate-package')
    def validate_package(self, request):
        """
        Validate all compatibility rules for a solar package.
        
        POST /crm-api/products/compatibility/validate-package/
        {
            "package_id": 1
        }
        """
        from .serializers import PackageValidationSerializer
        from .services import CompatibilityValidationService
        
        serializer = PackageValidationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        solar_package = serializer.validated_data['package_id']
        
        # Validate compatibility
        compatibility_result = CompatibilityValidationService.validate_solar_package(solar_package)
        
        # Validate system size
        size_result = CompatibilityValidationService.validate_package_system_size(solar_package)
        
        return Response({
            'package': {
                'id': solar_package.id,
                'name': solar_package.name,
                'system_size': str(solar_package.system_size)
            },
            'compatibility': compatibility_result,
            'system_size': size_result,
            'overall_valid': compatibility_result['valid'] and size_result['valid']
        }, status=status.HTTP_200_OK)


class SolarPackageViewSet(viewsets.ReadOnlyModelViewSet):
    """Public read-only endpoint for solar packages."""
    serializer_class = SolarPackageSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        return SolarPackage.objects.filter(is_active=True).prefetch_related('package_products__product')


class ProductReviewViewSet(viewsets.ModelViewSet):
    """
    ViewSet for product reviews.
    - list: public, filtered by product_id, only approved reviews
    - create: public (AllowAny), new reviews start unapproved
    - other actions: require authentication
    """
    serializer_class = ProductReviewSerializer

    def get_queryset(self):
        from .models import ProductReview
        queryset = ProductReview.objects.all()
        if self.action == 'list':
            queryset = queryset.filter(is_approved=True)
            product_id = self.request.query_params.get('product_id')
            if product_id:
                queryset = queryset.filter(product_id=product_id)
        return queryset

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'create']:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def perform_create(self, serializer):
        serializer.save(is_approved=False)


class CouponViewSet(viewsets.ModelViewSet):
    """
    Admin-only CRUD for discount coupons. Coupons are never listed publicly -
    a customer redeems one by code via CartViewSet.apply_coupon, they aren't
    browsable.
    """
    queryset = Coupon.objects.all()
    serializer_class = CouponSerializer
    permission_classes = [permissions.IsAdminUser]


class ProductImageViewSet(viewsets.ModelViewSet):
    """
    Staff-only CRUD for product images. Public shop pages get images via the
    nested read-only ProductSerializer.images field - this endpoint is what
    the admin dashboard uses to upload/edit/delete/reorder them.
    """
    queryset = ProductImage.objects.all()
    serializer_class = ProductImageSerializer
    permission_classes = [permissions.IsAdminUser]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        queryset = super().get_queryset()
        product_id = self.request.query_params.get('product_id')
        if product_id:
            queryset = queryset.filter(product_id=product_id)
        return queryset


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def notify_stock(request):
    """
    Create a StockNotification for a product.

    POST body: { product_id, email (optional), phone (optional) }
    Returns 201 on success.
    """
    from .models import StockNotification, Product as _Product
    from .serializers import StockNotificationSerializer

    product_id = request.data.get('product_id')
    email = request.data.get('email', '').strip() or None
    phone = request.data.get('phone', '').strip() or None

    if not product_id:
        return Response({'error': 'product_id is required'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        product = _Product.objects.get(id=product_id)
    except _Product.DoesNotExist:
        return Response({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)

    if not email and not phone:
        return Response({'error': 'At least one of email or phone is required'}, status=status.HTTP_400_BAD_REQUEST)

    notification = StockNotification.objects.create(
        product=product,
        email=email,
        phone=phone,
    )
    serializer = StockNotificationSerializer(notification)
    return Response(serializer.data, status=status.HTTP_201_CREATED)
