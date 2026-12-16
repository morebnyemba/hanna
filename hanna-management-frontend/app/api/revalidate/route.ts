/**
 * POST /api/revalidate   Header: x-revalidate-secret: <SHOP_REVALIDATE_SECRET>
 * Body (optional): {"tags": ["shop"]}
 *
 * Called by the backend (debounced) when products, prices, stock, images or
 * categories change, so storefront pages refresh within seconds instead of
 * waiting for the time-based revalidation window.
 */
import { revalidateTag } from 'next/cache';
import { timingSafeEqual } from 'node:crypto';
import { NextResponse, type NextRequest } from 'next/server';

const ALLOWED_TAGS = new Set(['shop']);

function secretMatches(given: string | null): boolean {
  const expected = process.env.SHOP_REVALIDATE_SECRET;
  if (!expected || !given) return false;
  const a = Buffer.from(given);
  const b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(request: NextRequest) {
  if (!secretMatches(request.headers.get('x-revalidate-secret'))) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }
  let tags = ['shop'];
  try {
    const body = await request.json();
    if (Array.isArray(body?.tags)) tags = body.tags.filter((t: unknown) => typeof t === 'string' && ALLOWED_TAGS.has(t));
  } catch {
    /* empty body: default tag */
  }
  for (const tag of tags) revalidateTag(tag, 'max');
  return NextResponse.json({ revalidated: tags, at: Date.now() });
}
