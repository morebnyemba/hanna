"""
Shop sections: the top-level verticals the storefront is organised into
(Solar, Appliances, Phones, ...).

A product's section is derived from its category tree rather than stored on
the product: walk the category's ``parent`` chain to the root, slugify the
root's name, and match it against ``SHOP_SECTIONS``. So to put a product in
"Appliances", give it a category that is (or sits under) a root category
named "Appliances" — no schema change, no per-product field to keep in sync.

Matching is prefix-tolerant: a root named "Phones & Tablets" (slug
``phones-tablets``) still maps to the ``phones`` section. Products whose root
category matches no section get ``None``; the storefront then falls back to
keyword matching for them, so uncategorised legacy products keep showing up.
"""
from typing import Dict, Iterable, Optional, Set

from django.utils.text import slugify

# slug -> (canonical root category name, Google Product Category for Meta).
# Order matters only for prefix matching: the first key that matches wins.
SHOP_SECTIONS: Dict[str, Dict[str, str]] = {
    'solar': {
        'name': 'Solar',
        'description': 'Solar panels, batteries, inverters and complete solar packages.',
        # Left blank on purpose: set the exact taxonomy in admin if you sync solar to Meta.
        'google_product_category': '',
    },
    'appliances': {
        'name': 'Appliances',
        'description': 'Fridges, freezers, stoves, washing machines, microwaves and other home appliances.',
        'google_product_category': 'Home & Garden > Household Appliances',
    },
    'phones': {
        'name': 'Phones',
        'description': 'Smartphones, feature phones, tablets and phone accessories.',
        'google_product_category': 'Electronics > Communications > Telephony > Mobile Phones',
    },
    'starlink': {
        'name': 'Starlink',
        'description': 'Starlink kits, accessories and installation.',
        'google_product_category': 'Electronics > Networking',
    },
    'tech': {
        'name': 'Tech',
        'description': 'Computers, electronics, smart home devices and accessories.',
        'google_product_category': 'Electronics',
    },
    'furniture': {
        'name': 'Furniture',
        'description': 'Fitted, bedroom, kitchen and luxury furniture.',
        'google_product_category': 'Furniture',
    },
}


def section_for_slug(root_slug: str) -> Optional[str]:
    """Map a root category slug to a section key, or None."""
    for key in SHOP_SECTIONS:
        if root_slug == key or root_slug.startswith(key + '-'):
            return key
    return None


def build_category_section_map() -> Dict[int, Optional[str]]:
    """
    Return ``{category_id: section_key_or_None}`` for every category.

    One query over the (small) category table; the parent walk happens in
    Python with a visited-set so a corrupt cycle can't loop forever.
    """
    from .models import ProductCategory

    rows = {
        pk: (parent_id, name)
        for pk, parent_id, name in ProductCategory.objects.values_list('id', 'parent_id', 'name')
    }
    result: Dict[int, Optional[str]] = {}

    for pk in rows:
        chain = []
        current = pk
        seen = set()
        section = None
        while current is not None and current in rows and current not in seen:
            if current in result:
                section = result[current]
                break
            seen.add(current)
            chain.append(current)
            parent_id, name = rows[current]
            if parent_id is None or parent_id not in rows:
                section = section_for_slug(slugify(name))
                break
            current = parent_id
        for node in chain:
            result[node] = section
    return result


def category_ids_for_sections(section_keys: Iterable[str],
                              section_map: Optional[Dict[int, Optional[str]]] = None) -> Set[int]:
    keys = set(section_keys)
    if section_map is None:
        section_map = build_category_section_map()
    return {cid for cid, sec in section_map.items() if sec in keys}


def ensure_section_categories(dry_run: bool = False):
    """
    Create any missing top-level section categories. Idempotent.

    An existing category with the same name (case-insensitive) is reused and
    never renamed. If it is nested under another category it is reported, not
    moved — moving it would silently pull its products out of whatever section
    they are in today. Returns a list of {key, name, status, detail} dicts.
    """
    from .models import ProductCategory

    report = []
    for key, spec in SHOP_SECTIONS.items():
        name = spec['name']
        existing = ProductCategory.objects.filter(name__iexact=name).first()

        if existing is None:
            if not dry_run:
                ProductCategory.objects.create(
                    name=name,
                    description=spec['description'],
                    google_product_category=spec['google_product_category'] or None,
                )
            report.append({'key': key, 'name': name, 'status': 'created', 'detail': ''})
            continue

        if existing.parent_id is not None:
            report.append({
                'key': key, 'name': existing.name, 'status': 'nested',
                'detail': f"nested under '{existing.parent}'; it will not act as the '{key}' "
                          f"section until it is moved to the top level (no parent).",
            })
            continue

        changed = []
        if not existing.google_product_category and spec['google_product_category']:
            existing.google_product_category = spec['google_product_category']
            changed.append('google_product_category')
        if not existing.description:
            existing.description = spec['description']
            changed.append('description')
        if changed and not dry_run:
            existing.save(update_fields=changed + ['updated_at'])
        report.append({
            'key': key, 'name': existing.name, 'status': 'exists',
            'detail': f"filled {', '.join(changed)}" if changed else '',
        })
    return report


# Keyword fallback per section, for products whose category tree doesn't put
# them in any section yet (legacy / uncategorised stock). Matched at the start
# of a word in name, description or category name, so "phone" finds "phones"
# but not "headphones". Mirrors the storefront's previous client-side rules.
SECTION_KEYWORDS: Dict[str, list] = {
    'solar': ['solar', 'panel', 'battery', 'inverter', 'photovoltaic', 'pv', 'off-grid', 'hybrid'],
    'appliances': [
        'appliance', 'fridge', 'refrigerator', 'freezer', 'stove', 'cooker', 'oven', 'microwave',
        'washing machine', 'washer', 'tumble dryer', 'dishwasher', 'kettle', 'blender', 'toaster',
        'air fryer', 'iron', 'vacuum', 'air conditioner', 'aircon', 'heater', 'water dispenser',
        'ceiling fan', 'standing fan', 'pedestal fan', 'hot plate',
    ],
    'phones': [
        'phone', 'smartphone', 'iphone', 'galaxy', 'tecno', 'itel', 'infinix', 'redmi', 'xiaomi',
        'huawei', 'nokia', 'oppo', 'vivo', 'tablet', 'ipad', 'phone case', 'screen protector',
        'earphone', 'earbuds', 'power bank', 'phone charger',
    ],
    'starlink': ['starlink', 'satellite', 'internet', 'wifi', 'router', 'dish', 'broadband'],
    'tech': [
        'tech', 'electronics', 'gadget', 'smart home', 'smartwatch', 'computer', 'laptop', 'desktop',
        'monitor', 'printer', 'router', 'speaker', 'headphone', 'camera',
    ],
    'furniture': ['furniture', 'sofa', 'couch', 'table', 'chair', 'wardrobe', 'cabinet', 'shelf', 'bed', 'desk'],
}

# Curated keyword collections inside a section (e.g. /shop/furniture/bedroom).
SECTION_COLLECTIONS: Dict[str, Dict[str, Dict[str, object]]] = {
    'furniture': {
        'fitted': {'name': 'Fitted Furniture', 'keywords': ['fitted', 'built-in', 'wardrobe', 'closet', 'cabinet', 'storage', 'bespoke']},
        'bedroom': {'name': 'Bedroom Furniture', 'keywords': ['bedroom', 'bed', 'mattress', 'dresser', 'bedside', 'nightstand', 'headboard']},
        'kitchen': {'name': 'Kitchen Furniture', 'keywords': ['kitchen', 'cabinet', 'countertop', 'island', 'pantry', 'cupboard']},
        'luxury': {'name': 'Luxury Furniture', 'keywords': ['luxury', 'premium', 'executive', 'designer', 'bespoke', 'handcrafted', 'leather']},
    },
}
