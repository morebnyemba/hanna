'use client';

import { useState } from 'react';
import { shopApi, toApiError } from '../_lib/client';
import type { ProductCardData } from '../_lib/types';
import { Button } from '../_ui/Button';
import { ProductCard } from './ProductCard';

/**
 * Appends the next page in place and records the page in the URL, so a
 * reload or a shared link lands on the same spot (the server renders that
 * page with a "Show earlier results" link above it).
 */
export function LoadMore({ apiQuery, page, pages, total, pageSize }: { apiQuery: string; page: number; pages: number; total: number; pageSize: number }) {
  const [extra, setExtra] = useState<ProductCardData[]>([]);
  const [current, setCurrent] = useState(page);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = Math.min(total, current * pageSize);

  const more = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = current + 1;
      const qs = new URLSearchParams(apiQuery);
      qs.set('page', String(next));
      const data = await shopApi.listing(qs.toString());
      setExtra((e) => [...e, ...data.results]);
      setCurrent(next);
      const url = new URL(window.location.href);
      url.searchParams.set('page', String(next));
      window.history.replaceState(window.history.state, '', url.toString());
    } catch (err) {
      setError(toApiError(err, 'Could not load more products.').message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {extra.length > 0 && (
        <ul className="mt-3 grid grid-cols-2 gap-3 sm:mt-4 sm:gap-4 md:grid-cols-3 xl:grid-cols-4">
          {extra.map((p) => (
            <li key={p.id}>
              <ProductCard product={p} />
            </li>
          ))}
        </ul>
      )}
      <div className="mt-8 flex flex-col items-center gap-3">
        <p className="text-sm text-ink-muted" aria-live="polite">
          Showing {shown} of {total}
        </p>
        <div className="h-1.5 w-48 overflow-hidden rounded-full bg-surface" aria-hidden>
          <div className="h-full bg-brand-600" style={{ width: `${Math.round((shown / Math.max(total, 1)) * 100)}%` }} />
        </div>
        {current < pages && (
          <Button variant="secondary" size="lg" onClick={more} disabled={busy}>
            {busy ? 'Loading…' : 'Load more'}
          </Button>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>
    </>
  );
}
