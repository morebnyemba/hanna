"""
Server-side catalogue queries for the storefront: search, filters, sorting,
facet counts and pagination. Replaces the old pattern of downloading every
product into the browser and filtering there.

Faceting is "disjunctive": each facet's counts are computed with every other
active filter applied but not its own, so choosing "Samsung" still shows how
many "LG" products there are.
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional

from django.db.models import Case, Count, F, IntegerField, Max, Min, Q, Value, When
from django.db.models.functions import Lower
from django.utils.text import slugify

from ..models import Product, ProductCategory
from ..sections import (
    SECTION_COLLECTIONS, SECTION_KEYWORDS, SHOP_SECTIONS, build_category_section_map,
)

DEFAULT_PAGE_SIZE = 24
MAX_PAGE_SIZE = 48
MAX_QUERY_LENGTH = 100
LOW_STOCK_THRESHOLD = 5

SORTS = ('relevance', 'featured', 'price_asc', 'price_desc', 'newest', 'name')


def product_slug(product) -> str:
    return f"{product.pk}-{slugify(product.name)[:80]}".rstrip('-')


def keyword_q(terms) -> Q:
    """Word-start match of any term in name, description or category name."""
    if not terms:
        return Q(pk__in=[])
    pattern = r'(^|[^a-z0-9])(' + '|'.join(re.escape(t.lower()) for t in terms) + ')'
    return (
        Q(name__iregex=pattern)
        | Q(description__iregex=pattern)
        | Q(category__name__iregex=pattern)
    )


class CategoryTree:
    """In-memory view of the (small) category table, built once per request."""

    def __init__(self):
        self.rows = {
            c['id']: c for c in ProductCategory.objects.values('id', 'name', 'parent_id')
        }
        self.children: Dict[Optional[int], List[int]] = {}
        for c in self.rows.values():
            self.children.setdefault(c['parent_id'], []).append(c['id'])
        self.by_slug = {slugify(c['name']): c['id'] for c in self.rows.values()}
        self.section_map = build_category_section_map()

    def slug(self, cid) -> str:
        return slugify(self.rows[cid]['name']) if cid in self.rows else ''

    def descendants(self, cid) -> set:
        out, stack = set(), [cid]
        while stack:
            cur = stack.pop()
            if cur in out:
                continue
            out.add(cur)
            stack.extend(self.children.get(cur, []))
        return out

    def ancestors(self, cid) -> List[int]:
        chain, seen = [], set()
        while cid is not None and cid in self.rows and cid not in seen:
            seen.add(cid)
            chain.append(cid)
            cid = self.rows[cid]['parent_id']
        return list(reversed(chain))

    def section_root(self, section) -> Optional[int]:
        for cid, row in self.rows.items():
            if row['parent_id'] is None and self.section_map.get(cid) == section:
                return cid
        return None

    def facet_bucket(self, cid, section) -> Optional[int]:
        """Roll a category up to the level shown in the category facet."""
        chain = self.ancestors(cid)
        if not chain:
            return None
        if section:
            root = self.section_root(section)
            if root in chain:
                idx = chain.index(root)
                return chain[idx + 1] if idx + 1 < len(chain) else None
        return chain[0]

    def breadcrumbs(self, cid):
        return [{'id': c, 'name': self.rows[c]['name'], 'slug': self.slug(c),
                 'section': self.section_map.get(c)} for c in self.ancestors(cid)]


@dataclass
class ListingParams:
    section: str = ''
    collection: str = ''
    category: str = ''
    q: str = ''
    brands: List[str] = field(default_factory=list)
    min_price: Optional[Decimal] = None
    max_price: Optional[Decimal] = None
    in_stock: bool = False
    on_sale: bool = False
    sort: str = ''
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE

    @classmethod
    def from_query(cls, qp):
        def dec(name):
            raw = (qp.get(name) or '').strip()
            if not raw:
                return None
            try:
                value = Decimal(raw)
            except InvalidOperation:
                return None
            return value if value >= 0 else None

        def intval(name, default, lo, hi):
            try:
                return max(lo, min(hi, int(qp.get(name) or default)))
            except (TypeError, ValueError):
                return default

        section = (qp.get('section') or '').strip().lower()
        if section not in SHOP_SECTIONS:
            section = ''
        collection = (qp.get('collection') or '').strip().lower()
        if collection not in SECTION_COLLECTIONS.get(section, {}):
            collection = ''
        brands = [b.strip() for b in (qp.get('brand') or '').split(',') if b.strip()][:20]
        sort = (qp.get('sort') or '').strip()
        return cls(
            section=section,
            collection=collection,
            category=(qp.get('category') or '').strip().lower()[:120],
            q=' '.join((qp.get('q') or '').split())[:MAX_QUERY_LENGTH],
            brands=brands,
            min_price=dec('min'),
            max_price=dec('max'),
            in_stock=(qp.get('in_stock') or '').lower() in ('1', 'true', 'yes'),
            on_sale=(qp.get('on_sale') or '').lower() in ('1', 'true', 'yes'),
            sort=sort if sort in SORTS else '',
            page=intval('page', 1, 1, 10_000),
            page_size=intval('page_size', DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE),
        )

    def cache_key(self) -> str:
        return '|'.join(str(x) for x in (
            self.section, self.collection, self.category, self.q.lower(),
            ','.join(sorted(b.lower() for b in self.brands)), self.min_price, self.max_price,
            int(self.in_stock), int(self.on_sale), self.effective_sort, self.page, self.page_size,
        ))

    @property
    def effective_sort(self) -> str:
        if self.sort:
            return self.sort
        return 'relevance' if self.q else 'featured'


def public_products():
    return Product.objects.filter(is_active=True, published=True)


class Listing:
    def __init__(self, params: ListingParams, tree: Optional[CategoryTree] = None):
        self.p = params
        self.tree = tree or CategoryTree()

    # --- filters ---------------------------------------------------------
    def _section_q(self) -> Q:
        p, tree = self.p, self.tree
        if not p.section:
            return Q()
        in_section = {cid for cid, s in tree.section_map.items() if s == p.section}
        in_any_section = {cid for cid, s in tree.section_map.items() if s}
        unassigned = Q(category__isnull=True) | ~Q(category_id__in=in_any_section)
        if p.collection:
            terms = SECTION_COLLECTIONS[p.section][p.collection]['keywords']
            return (Q(category_id__in=in_section) | unassigned) & keyword_q(terms)
        return Q(category_id__in=in_section) | (unassigned & keyword_q(SECTION_KEYWORDS.get(p.section, [])))

    def _search_q(self) -> Q:
        q = Q()
        for token in self.p.q.split()[:8]:
            q &= (
                Q(name__icontains=token) | Q(brand__icontains=token) | Q(sku__iexact=token)
                | Q(description__icontains=token) | Q(category__name__icontains=token)
                | Q(short_description__icontains=token)
            )
        return q

    def _category_q(self) -> Q:
        cid = self.tree.by_slug.get(self.p.category)
        if not self.p.category:
            return Q()
        if cid is None:
            return Q(pk__in=[])
        return Q(category_id__in=self.tree.descendants(cid))

    def _brand_q(self) -> Q:
        q = Q()
        for b in self.p.brands:
            q |= Q(brand__iexact=b)
        return q

    def _price_q(self) -> Q:
        q = Q()
        if self.p.min_price is not None:
            q &= Q(price__gte=self.p.min_price)
        if self.p.max_price is not None:
            q &= Q(price__lte=self.p.max_price)
        return q

    def filtered(self, skip=()):
        qs = public_products().filter(self._section_q())
        if self.p.q:
            qs = qs.filter(self._search_q())
        if 'category' not in skip:
            qs = qs.filter(self._category_q())
        if 'brand' not in skip and self.p.brands:
            qs = qs.filter(self._brand_q())
        if 'price' not in skip:
            qs = qs.filter(self._price_q())
        if 'in_stock' not in skip and self.p.in_stock:
            qs = qs.filter(stock_quantity__gt=0)
        if 'on_sale' not in skip and self.p.on_sale:
            qs = qs.filter(compare_at_price__gt=F('price'))
        return qs

    # --- ordering --------------------------------------------------------
    def ordered(self, qs):
        in_stock_first = Case(When(stock_quantity__gt=0, then=Value(0)), default=Value(1), output_field=IntegerField())
        sort = self.p.effective_sort
        if sort == 'relevance' and self.p.q:
            q = self.p.q
            score = (
                Case(When(name__iexact=q, then=Value(100)), default=Value(0), output_field=IntegerField())
                + Case(When(sku__iexact=q, then=Value(90)), default=Value(0), output_field=IntegerField())
                + Case(When(name__istartswith=q, then=Value(50)), default=Value(0), output_field=IntegerField())
                + Case(When(name__icontains=q, then=Value(30)), default=Value(0), output_field=IntegerField())
                + Case(When(brand__iexact=q, then=Value(25)), default=Value(0), output_field=IntegerField())
                + Case(When(category__name__icontains=q, then=Value(10)), default=Value(0), output_field=IntegerField())
            )
            return qs.annotate(_score=score, _oos=in_stock_first).order_by('-_score', '_oos', '-featured', 'name', 'pk')
        if sort == 'price_asc':
            return qs.order_by(F('price').asc(nulls_last=True), 'name', 'pk')
        if sort == 'price_desc':
            return qs.order_by(F('price').desc(nulls_last=True), 'name', 'pk')
        if sort == 'newest':
            return qs.order_by('-created_at', 'pk')
        if sort == 'name':
            return qs.order_by('name', 'pk')
        return qs.annotate(_oos=in_stock_first).order_by('_oos', '-featured', '-created_at', 'pk')

    # --- facets ----------------------------------------------------------
    def facets(self):
        tree, section = self.tree, self.p.section
        cat_counts: Dict[int, int] = {}
        for row in self.filtered(skip=('category',)).values('category_id').annotate(n=Count('id')):
            if row['category_id'] is None:
                continue
            bucket = tree.facet_bucket(row['category_id'], section)
            if bucket is not None:
                cat_counts[bucket] = cat_counts.get(bucket, 0) + row['n']
        categories = sorted(
            ({'slug': tree.slug(cid), 'name': tree.rows[cid]['name'], 'count': n} for cid, n in cat_counts.items()),
            key=lambda c: (-c['count'], c['name']),
        )

        brand_counts: Dict[str, Dict] = {}
        brand_rows = (
            self.filtered(skip=('brand',)).exclude(brand__isnull=True).exclude(brand='')
            .values('brand').annotate(n=Count('id'))
        )
        for row in brand_rows:
            key = row['brand'].strip().lower()
            entry = brand_counts.setdefault(key, {'name': row['brand'].strip(), 'count': 0})
            entry['count'] += row['n']
        brands = sorted(brand_counts.values(), key=lambda b: (-b['count'], b['name'].lower()))[:40]

        price = self.filtered(skip=('price',)).filter(price__isnull=False).aggregate(lo=Min('price'), hi=Max('price'))
        return {
            'categories': categories,
            'brands': brands,
            'price': {'min': price['lo'], 'max': price['hi']},
            'in_stock_count': self.filtered(skip=('in_stock',)).filter(stock_quantity__gt=0).count(),
            'on_sale_count': self.filtered(skip=('on_sale',)).filter(compare_at_price__gt=F('price')).count(),
        }

    def page(self):
        qs = self.ordered(self.filtered())
        total = qs.count()
        start = (self.p.page - 1) * self.p.page_size
        rows = list(
            qs.select_related('category')
            .prefetch_related('images', 'tags', 'reviews', 'variants')[start:start + self.p.page_size]
        )
        pages = max(1, -(-total // self.p.page_size))
        return rows, total, pages


def suggest(query: str, limit: int = 6):
    """Typeahead: matching products and categories for a short query."""
    q = ' '.join((query or '').split())[:MAX_QUERY_LENGTH]
    if len(q) < 2:
        return [], []
    params = ListingParams(q=q, page_size=limit)
    listing = Listing(params)
    products = list(listing.ordered(listing.filtered()).select_related('category').prefetch_related('images')[:limit])
    tree = listing.tree
    categories = []
    for cid, row in tree.rows.items():
        if q.lower() in row['name'].lower():
            categories.append({'slug': tree.slug(cid), 'name': row['name'], 'section': tree.section_map.get(cid)})
    categories.sort(key=lambda c: (not c['name'].lower().startswith(q.lower()), c['name']))
    return products, categories[:4]
