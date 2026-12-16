import Image from 'next/image';
import Link from 'next/link';
import { whatsappLink } from '../_lib/format';
import { sectionMeta } from '../_lib/sections';
import { cn } from '@/lib/utils';
import { hasFilters, type ListingQuery, listingHref, toSearchParams } from '../_lib/listing';
import type { ListingResponse } from '../_lib/types';
import { ButtonLink } from '../_ui/Button';
import { Icon } from '../_ui/Icon';
import { Breadcrumbs } from './Breadcrumbs';
import { ListingTracker } from './Trackers';
import { FilterSidebar, MobileFilterButton, SortSelect } from './ListingControls';
import { LoadMore } from './LoadMore';
import { ProductGrid } from './ProductCard';

function Chips({ base, query, data }: { base: string; query: ListingQuery; data: ListingResponse }) {
  const chips: { label: string; href: string }[] = [];
  if (query.q) chips.push({ label: `“${query.q}”`, href: listingHref(base, { ...query, q: undefined }) });
  if (query.category) {
    const name = data.facets.categories.find((c) => c.slug === query.category)?.name || query.category;
    chips.push({ label: name, href: listingHref(base, { ...query, category: undefined }) });
  }
  (query.brand || []).forEach((b) => chips.push({ label: b, href: listingHref(base, { ...query, brand: query.brand?.filter((x) => x !== b) }) }));
  if (query.min || query.max) chips.push({ label: `$${query.min || '0'} – ${query.max ? `$${query.max}` : 'any'}`, href: listingHref(base, { ...query, min: undefined, max: undefined }) });
  if (query.in_stock) chips.push({ label: 'In stock', href: listingHref(base, { ...query, in_stock: false }) });
  if (query.on_sale) chips.push({ label: 'On sale', href: listingHref(base, { ...query, on_sale: false }) });
  if (!chips.length) return null;
  return (
    <ul className="flex flex-wrap items-center gap-2" aria-label="Active filters">
      {chips.map((c) => (
        <li key={c.label}>
          <Link href={c.href} scroll={false} className="inline-flex h-9 items-center gap-1 rounded-full bg-brand-50 pl-3 pr-2 text-sm font-medium text-brand-800 hover:bg-brand-100" aria-label={`Remove filter ${c.label}`}>
            {c.label} <Icon name="close" className="h-4 w-4" />
          </Link>
        </li>
      ))}
      <li>
        <Link href={query.q ? listingHref(base, { q: query.q }) : base} scroll={false} className="text-sm font-semibold text-ink-muted underline-offset-2 hover:underline">
          Clear all
        </Link>
      </li>
    </ul>
  );
}

export function ListingView({
  base,
  title,
  intro,
  breadcrumbs,
  query,
  data,
  apiParams,
  listName,
  section,
  children,
}: {
  base: string;
  title: string;
  intro?: string;
  breadcrumbs: { label: string; href?: string }[];
  query: ListingQuery;
  data: ListingResponse | null;
  apiParams: Record<string, string>;
  listName: string;
  /** Department key: gives the header its colour and icon. */
  section?: string;
  children?: React.ReactNode;
}) {
  const meta = sectionMeta(section);
  const help = whatsappLink(query.q ? `Hi Hanna, I'm looking for "${query.q}". Can you help?` : `Hi Hanna, I'm looking for something in ${title}.`);
  if (!data) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-16 text-center">
        <h1 className="text-2xl font-bold">{title}</h1>
        <p className="mt-3 text-ink-muted">We couldn’t load products just now. Please try again in a moment.</p>
        <ButtonLink href={listingHref(base, query)} className="mt-6">
          Try again
        </ButtonLink>
      </div>
    );
  }
  const apiQuery = new URLSearchParams({ ...apiParams, ...Object.fromEntries(toSearchParams({ ...query, page: undefined })) }).toString();
  const filtered = hasFilters(query);
  return (
    <div className="mx-auto max-w-7xl px-4 py-6">
      <Breadcrumbs items={breadcrumbs} />
      {meta ? (
        <div className={cn('relative mt-3 overflow-hidden rounded-3xl bg-gradient-to-br px-5 py-6 sm:px-8 sm:py-10', meta.accent.gradient)}>
          <div
            aria-hidden
            className="absolute inset-y-0 right-0 hidden w-[55%] sm:block"
            style={{ maskImage: 'linear-gradient(to right, transparent, black 55%)', WebkitMaskImage: 'linear-gradient(to right, transparent, black 55%)' }}
          >
            <Image src={meta.photo} alt="" fill priority sizes="55vw" className="object-cover" />
          </div>
          <div className="relative sm:max-w-[60%]">
          <p className={cn('text-xs font-bold uppercase tracking-wider', meta.accent.text)}>{meta.tagline}</p>
          <h1 className="mt-1 text-2xl font-black tracking-tight sm:text-4xl">{title}</h1>
          {intro && <p className="mt-2 max-w-2xl text-sm text-ink-muted sm:text-base">{intro}</p>}
          {children}
          </div>
        </div>
      ) : (
        <>
          <div className="mt-3 flex flex-col gap-1">
            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">{title}</h1>
            {intro && <p className="max-w-3xl text-sm text-ink-muted sm:text-base">{intro}</p>}
          </div>
          {children}
        </>
      )}
      <div className="mt-6 flex gap-8">
        <FilterSidebar base={base} query={query} facets={data.facets} />
        <div className="min-w-0 flex-1">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-ink-muted" aria-live="polite">
              {data.count} {data.count === 1 ? 'product' : 'products'}
            </p>
            <div className="flex items-center gap-2">
              <MobileFilterButton base={base} query={query} facets={data.facets} count={data.count} />
              <SortSelect base={base} query={query} />
            </div>
          </div>
          <div className="mb-4">
            <Chips base={base} query={query} data={data} />
          </div>
          {data.page > 1 && (
            <p className="mb-4 text-center">
              <Link href={listingHref(base, { ...query, page: undefined })} className="text-sm font-semibold text-brand-700 hover:underline">
                ← Show earlier results
              </Link>
            </p>
          )}
          {data.results.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line px-6 py-14 text-center">
              <p className="text-lg font-semibold">{filtered ? 'No products match these filters' : 'Nothing here yet'}</p>
              <p className="mx-auto mt-2 max-w-md text-sm text-ink-muted">
                {filtered ? 'Try removing a filter or searching for something broader.' : 'New stock is on the way.'} We can also source items for you.
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-3">
                {filtered && (
                  <ButtonLink href={base} variant="secondary">
                    Clear filters
                  </ButtonLink>
                )}
                {help && (
                  <ButtonLink href={help} variant="whatsapp">
                    Ask us on WhatsApp
                  </ButtonLink>
                )}
              </div>
            </div>
          ) : (
            <>
              <ProductGrid products={data.results} priorityCount={data.page === 1 ? 4 : 0} />
              <LoadMore apiQuery={apiQuery} page={data.page} pages={data.pages} total={data.count} pageSize={data.page_size} />
              {data.pages <= 1 && help && (
                <div className="mt-6 flex flex-col items-start gap-3 rounded-2xl border border-dashed border-line p-5 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="font-semibold">Can’t find what you need?</p>
                    <p className="text-sm text-ink-muted">Tell us the model or what it’s for. We can source it and quote you on WhatsApp.</p>
                  </div>
                  <ButtonLink href={help} variant="whatsapp" className="shrink-0">
                    Request a product
                  </ButtonLink>
                </div>
              )}
              <ListingTracker listName={listName} products={data.results} query={query.q} />
            </>
          )}
        </div>
      </div>
    </div>
  );
}
