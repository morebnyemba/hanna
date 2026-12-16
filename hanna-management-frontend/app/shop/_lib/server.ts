/**
 * Server-side data access for storefront pages (Server Components only).
 *
 * Responses are cached in Next's data cache for REVALIDATE seconds and tagged
 * 'shop', so the backend can purge everything at once via /api/revalidate
 * when the catalogue changes. Pages render dynamically per request, but the
 * backend is only hit when the cache is cold or purged.
 */
import { notFound } from 'next/navigation';
import type { ListingQuery } from './listing';
import { toSearchParams } from './listing';
import type { HomeData, ListingResponse, ProductDetail, SectionSummary } from './types';

const API_BASE = (
  process.env.SHOP_API_INTERNAL_URL || process.env.NEXT_PUBLIC_API_URL || 'https://backend.hanna.co.zw'
).replace(/\/$/, '');
const REVALIDATE = Number(process.env.SHOP_REVALIDATE_SECONDS || 300);

export class ShopApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function shopGet<T>(path: string, { revalidate = REVALIDATE }: { revalidate?: number } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (process.env.SHOP_SERVER_KEY) headers['X-Shop-Server-Key'] = process.env.SHOP_SERVER_KEY;
  const res = await fetch(`${API_BASE}${path}`, {
    headers,
    next: { revalidate, tags: ['shop'] },
    signal: AbortSignal.timeout(10_000),
  });
  if (!res.ok) throw new ShopApiError(`Shop API ${res.status} for ${path}`, res.status);
  return (await res.json()) as T;
}

export function getListing(params: ListingQuery & { section?: string; collection?: string; page_size?: number }) {
  const sp = toSearchParams(params);
  if (params.section) sp.set('section', params.section);
  if (params.collection) sp.set('collection', params.collection);
  if (params.page_size) sp.set('page_size', String(params.page_size));
  return shopGet<ListingResponse>(`/crm-api/shop/products/?${sp.toString()}`);
}

/** Never throws: listings degrade to an empty state if the API is down. */
export async function getListingSafe(params: Parameters<typeof getListing>[0]): Promise<ListingResponse | null> {
  try {
    return await getListing(params);
  } catch (err) {
    console.error('[shop] listing fetch failed', err);
    return null;
  }
}

export async function getProduct(id: number): Promise<ProductDetail> {
  try {
    return await shopGet<ProductDetail>(`/crm-api/shop/products/${id}/`);
  } catch (err) {
    if (err instanceof ShopApiError && err.status === 404) notFound();
    throw err;
  }
}

export async function getSections(): Promise<SectionSummary[]> {
  try {
    const data = await shopGet<{ sections: SectionSummary[] }>('/crm-api/shop/sections/');
    return data.sections;
  } catch (err) {
    console.error('[shop] sections fetch failed', err);
    return [];
  }
}

export async function getSitemapEntries() {
  return shopGet<{ products: { slug: string; updated_at: string | null }[]; categories: { slug: string; section: string | null }[] }>(
    '/crm-api/shop/sitemap/',
    { revalidate: 3600 },
  );
}

/** Home merchandising (section photos, kits, brands, reviews). Never throws. */
export async function getHome(): Promise<HomeData> {
  try {
    return await shopGet<HomeData>('/crm-api/shop/home/');
  } catch (err) {
    console.error('[shop] home fetch failed', err);
    return { sections: [], kits: [], brands: [], reviews: { average: null, count: 0, highlights: [] } };
  }
}
