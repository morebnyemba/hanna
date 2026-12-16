'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';
import { cn } from '@/lib/utils';
import { formatMoney } from '../_lib/format';
import { type ListingQuery, listingHref, SORT_OPTIONS } from '../_lib/listing';
import type { Facets } from '../_lib/types';
import { Button } from '../_ui/Button';
import { Icon } from '../_ui/Icon';
import { Sheet } from '../_ui/Sheet';

function useNavigate(base: string) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const navigate = (q: ListingQuery) => start(() => router.push(listingHref(base, { ...q, page: undefined }), { scroll: false }));
  return { navigate, pending };
}

export function SortSelect({ base, query }: { base: string; query: ListingQuery }) {
  const { navigate, pending } = useNavigate(base);
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="hidden text-ink-muted sm:inline">Sort</span>
      <select
        value={query.sort || ''}
        onChange={(e) => navigate({ ...query, sort: e.target.value || undefined })}
        className={cn('h-11 rounded-xl border border-line bg-white px-3 text-sm font-medium', pending && 'opacity-60')}
        aria-label="Sort products"
      >
        {SORT_OPTIONS.map((o) => (
          <option key={o.value} value={o.value}>
            {o.value === '' && query.q ? 'Best match' : o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function FilterGroup({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="border-b border-line py-4 first:pt-0">
      <legend className="mb-2 text-sm font-bold">{title}</legend>
      {children}
    </fieldset>
  );
}

function FilterBody({ base, query, facets, onDone }: { base: string; query: ListingQuery; facets: Facets; onDone?: () => void }) {
  const { navigate, pending } = useNavigate(base);
  const [min, setMin] = useState(query.min || '');
  const [max, setMax] = useState(query.max || '');
  // Reset the inputs when the URL's price range changes (adjust-state-during-render pattern).
  const rangeKey = `${query.min || ''}|${query.max || ''}`;
  const [seenRange, setSeenRange] = useState(rangeKey);
  if (seenRange !== rangeKey) {
    setSeenRange(rangeKey);
    setMin(query.min || '');
    setMax(query.max || '');
  }
  const go = (q: ListingQuery) => {
    navigate(q);
    onDone?.();
  };
  const brands = new Set((query.brand || []).map((b) => b.toLowerCase()));

  return (
    <div className={cn('transition-opacity', pending && 'opacity-60')} aria-busy={pending}>
      {facets.categories.length > 0 && (
        <FilterGroup title="Category">
          <ul className="space-y-1">
            {query.category && (
              <li>
                <button type="button" className="flex min-h-9 items-center gap-1 text-sm font-medium text-brand-700" onClick={() => go({ ...query, category: undefined })}>
                  <Icon name="chevronLeft" className="h-4 w-4" /> All categories
                </button>
              </li>
            )}
            {facets.categories.map((c) => (
              <li key={c.slug}>
                <button
                  type="button"
                  onClick={() => go({ ...query, category: query.category === c.slug ? undefined : c.slug })}
                  className={cn('flex min-h-9 w-full items-center justify-between rounded-lg px-2 text-left text-sm hover:bg-surface', query.category === c.slug && 'bg-brand-50 font-semibold text-brand-800')}
                  aria-pressed={query.category === c.slug}
                >
                  <span>{c.name}</span>
                  <span className="text-ink-subtle">{c.count}</span>
                </button>
              </li>
            ))}
          </ul>
        </FilterGroup>
      )}

      <FilterGroup title="Availability">
        <label className="flex min-h-9 cursor-pointer items-center gap-3 text-sm">
          <input type="checkbox" className="h-5 w-5 rounded accent-brand-600" checked={Boolean(query.in_stock)} onChange={(e) => go({ ...query, in_stock: e.target.checked })} />
          In stock only <span className="text-ink-subtle">({facets.in_stock_count})</span>
        </label>
        {facets.on_sale_count > 0 && (
          <label className="flex min-h-9 cursor-pointer items-center gap-3 text-sm">
            <input type="checkbox" className="h-5 w-5 rounded accent-brand-600" checked={Boolean(query.on_sale)} onChange={(e) => go({ ...query, on_sale: e.target.checked })} />
            On sale <span className="text-ink-subtle">({facets.on_sale_count})</span>
          </label>
        )}
      </FilterGroup>

      {facets.brands.length > 0 && (
        <FilterGroup title="Brand">
          <ul className="max-h-64 space-y-0.5 overflow-y-auto">
            {facets.brands.map((b) => {
              const checked = brands.has(b.name.toLowerCase());
              return (
                <li key={b.name}>
                  <label className="flex min-h-9 cursor-pointer items-center gap-3 text-sm">
                    <input
                      type="checkbox"
                      className="h-5 w-5 rounded accent-brand-600"
                      checked={checked}
                      onChange={() =>
                        go({
                          ...query,
                          brand: checked ? (query.brand || []).filter((x) => x.toLowerCase() !== b.name.toLowerCase()) : [...(query.brand || []), b.name],
                        })
                      }
                    />
                    <span className="flex-1">{b.name}</span>
                    <span className="text-ink-subtle">{b.count}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </FilterGroup>
      )}

      {facets.price.min !== null && facets.price.max !== null && Number(facets.price.max) > Number(facets.price.min) && (
        <FilterGroup title="Price (USD)">
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              go({ ...query, min: min || undefined, max: max || undefined });
            }}
          >
            <label className="flex-1 text-xs text-ink-muted">
              Min
              <input inputMode="decimal" value={min} onChange={(e) => setMin(e.target.value.replace(/[^\d.]/g, ''))} placeholder={String(Math.floor(Number(facets.price.min)))} className="mt-1 h-11 w-full rounded-xl border border-line px-3 text-[16px] text-ink sm:text-sm" />
            </label>
            <label className="flex-1 text-xs text-ink-muted">
              Max
              <input inputMode="decimal" value={max} onChange={(e) => setMax(e.target.value.replace(/[^\d.]/g, ''))} placeholder={String(Math.ceil(Number(facets.price.max)))} className="mt-1 h-11 w-full rounded-xl border border-line px-3 text-[16px] text-ink sm:text-sm" />
            </label>
            <Button type="submit" variant="secondary" size="md">
              Go
            </Button>
          </form>
          <p className="mt-2 text-xs text-ink-subtle">
            {formatMoney(facets.price.min)} – {formatMoney(facets.price.max)}
          </p>
        </FilterGroup>
      )}
    </div>
  );
}

export function FilterSidebar(props: { base: string; query: ListingQuery; facets: Facets }) {
  return (
    <aside aria-label="Filters" className="hidden w-60 shrink-0 lg:block">
      <FilterBody {...props} />
    </aside>
  );
}

export function MobileFilterButton({ base, query, facets, count }: { base: string; query: ListingQuery; facets: Facets; count: number }) {
  const [open, setOpen] = useState(false);
  const active = (query.category ? 1 : 0) + (query.brand?.length || 0) + (query.min || query.max ? 1 : 0) + (query.in_stock ? 1 : 0) + (query.on_sale ? 1 : 0);
  return (
    <>
      <Button variant="secondary" className="lg:hidden" onClick={() => setOpen(true)}>
        <Icon name="filter" className="h-4 w-4" /> Filters{active ? ` (${active})` : ''}
      </Button>
      <Sheet
        open={open}
        onOpenChange={setOpen}
        side="bottom"
        title="Filters"
        footer={
          <Button block size="lg" onClick={() => setOpen(false)}>
            Show {count} {count === 1 ? 'result' : 'results'}
          </Button>
        }
      >
        <div className="px-5 py-4">
          <FilterBody base={base} query={query} facets={facets} />
        </div>
      </Sheet>
    </>
  );
}
