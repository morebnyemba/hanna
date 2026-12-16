/**
 * Listing state lives in the URL: shareable, back-button friendly and
 * renderable on the server. These helpers parse and build those URLs.
 */
export interface ListingQuery {
  q?: string;
  category?: string;
  brand?: string[];
  min?: string;
  max?: string;
  in_stock?: boolean;
  on_sale?: boolean;
  sort?: string;
  page?: number;
}

export const SORT_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: 'Recommended' },
  { value: 'price_asc', label: 'Price: low to high' },
  { value: 'price_desc', label: 'Price: high to low' },
  { value: 'newest', label: 'Newest' },
  { value: 'name', label: 'Name A–Z' },
];

type RawParams = Record<string, string | string[] | undefined>;

function first(v: string | string[] | undefined): string {
  return (Array.isArray(v) ? v[0] : v) || '';
}

export function parseListingQuery(sp: RawParams): ListingQuery {
  const page = Number(first(sp.page)) || 1;
  return {
    q: first(sp.q).slice(0, 100) || undefined,
    category: first(sp.category) || undefined,
    brand: first(sp.brand).split(',').map((b) => b.trim()).filter(Boolean),
    min: first(sp.min) || undefined,
    max: first(sp.max) || undefined,
    in_stock: first(sp.in_stock) === '1',
    on_sale: first(sp.on_sale) === '1',
    sort: first(sp.sort) || undefined,
    page: page > 1 ? Math.floor(page) : undefined,
  };
}

export function toSearchParams(q: ListingQuery): URLSearchParams {
  const p = new URLSearchParams();
  if (q.q) p.set('q', q.q);
  if (q.category) p.set('category', q.category);
  if (q.brand && q.brand.length) p.set('brand', q.brand.join(','));
  if (q.min) p.set('min', q.min);
  if (q.max) p.set('max', q.max);
  if (q.in_stock) p.set('in_stock', '1');
  if (q.on_sale) p.set('on_sale', '1');
  if (q.sort) p.set('sort', q.sort);
  if (q.page && q.page > 1) p.set('page', String(q.page));
  return p;
}

export function listingHref(base: string, q: ListingQuery): string {
  const qs = toSearchParams(q).toString();
  return qs ? `${base}?${qs}` : base;
}

/** True when anything narrows the listing beyond the department itself. */
export function hasFilters(q: ListingQuery): boolean {
  return Boolean(q.q || q.category || (q.brand && q.brand.length) || q.min || q.max || q.in_stock || q.on_sale);
}
