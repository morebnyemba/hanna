"""
Merchandising data for the storefront home page, all from real catalogue
data (no invented social proof):

- a representative product photo per department (featured first),
- active solar kits with their contents and the saving vs. buying the parts,
- top brands by number of products on sale,
- approved review stats and recent 4-5 star highlights with comments.
"""
from decimal import Decimal

from django.db.models import Avg, Count, Q

from ..models import ProductReview, SolarPackage
from ..sections import SHOP_SECTIONS
from .catalog import CategoryTree, Listing, ListingParams, product_slug, public_products
from .serializers import media_url

MAX_KITS = 6
MAX_BRANDS = 12
MAX_HIGHLIGHTS = 6


def _first_image(product, request):
    images = list(product.images.all())
    if not images:
        return None
    return {'url': media_url(images[0].image, request), 'alt': images[0].alt_text or product.name}


def section_images(request, tree):
    out = []
    for key in SHOP_SECTIONS:
        qs = (
            Listing(ListingParams(section=key), tree).filtered()
            .filter(images__isnull=False)
            .order_by('-featured', '-pk')
            .prefetch_related('images')
            .distinct()
        )
        product = qs.first()
        out.append({'key': key, 'image': _first_image(product, request) if product else None})
    return out


def solar_kits(request):
    kits = (
        SolarPackage.objects.filter(is_active=True)
        .prefetch_related('package_products__product__images')
        .order_by('system_size', 'price')[:MAX_KITS]
    )
    out = []
    for kit in kits:
        items, parts_total, sellable = [], Decimal('0'), True
        image = None
        for pp in kit.package_products.all():
            p = pp.product
            on_sale = p.is_active and p.published
            if p.price is None or not on_sale:
                sellable = False
            else:
                parts_total += p.price * pp.quantity
            image = image or _first_image(p, request)
            items.append({
                'name': p.name,
                'quantity': pp.quantity,
                'slug': product_slug(p) if on_sale else None,
            })
        if not items:
            continue
        saving = parts_total - kit.price if sellable and parts_total > kit.price else Decimal('0')
        out.append({
            'id': kit.pk,
            'name': kit.name,
            'system_size': str(kit.system_size),
            'description': kit.description or '',
            'price': str(kit.price),
            'currency': kit.currency or 'USD',
            'parts_total': str(parts_total) if sellable else None,
            'saving': str(saving) if saving > 0 else None,
            'image': image,
            'items': items,
        })
    return out


def top_brands():
    rows = (
        public_products().exclude(brand__isnull=True).exclude(brand='')
        .values('brand').annotate(count=Count('id')).order_by('-count', 'brand')[:MAX_BRANDS]
    )
    return [{'name': r['brand'], 'count': r['count']} for r in rows]


def review_stats():
    approved = ProductReview.objects.filter(is_approved=True, product__in=public_products())
    agg = approved.aggregate(avg=Avg('rating'), n=Count('id'))
    highlights = (
        approved.filter(rating__gte=4).exclude(comment='')
        .select_related('product').order_by('-verified_purchase', '-created_at')[:MAX_HIGHLIGHTS]
    )
    return {
        'average': round(float(agg['avg']), 1) if agg['avg'] is not None else None,
        'count': agg['n'],
        'highlights': [
            {
                'name': r.reviewer_name.split()[0] if r.reviewer_name else 'Customer',
                'rating': r.rating,
                'comment': r.comment[:280],
                'verified': r.verified_purchase,
                'product_name': r.product.name,
                'product_slug': product_slug(r.product),
            }
            for r in highlights
        ],
    }


def build_home(request):
    tree = CategoryTree()
    return {
        'sections': section_images(request, tree),
        'kits': solar_kits(request),
        'brands': top_brands(),
        'reviews': review_stats(),
    }
