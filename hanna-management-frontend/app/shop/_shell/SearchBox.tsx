'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useId, useRef, useState } from 'react';
import { cn } from '@/lib/utils';
import { track } from '../_lib/analytics';
import { shopApi } from '../_lib/client';
import { formatMoney, productHref } from '../_lib/format';
import type { ProductCardData } from '../_lib/types';
import { Icon } from '../_ui/Icon';

type Suggestion =
  | { kind: 'category'; slug: string; name: string; href: string }
  | { kind: 'product'; product: ProductCardData; href: string }
  | { kind: 'all'; href: string; name: string };

/** Search with typeahead (ARIA combobox: arrows to move, Enter to open, Esc to close). */
export function SearchBox({ className, autoFocus = false, onNavigate }: { className?: string; autoFocus?: boolean; onNavigate?: () => void }) {
  const router = useRouter();
  const params = useSearchParams();
  const [value, setValue] = useState(params.get('q') || '');
  const [items, setItems] = useState<Suggestion[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [loading, setLoading] = useState(false);
  const listId = useId();
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const q = value.trim();
    if (q.length < 2) {
      setItems([]);
      return;
    }
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setLoading(true);
      try {
        const data = await shopApi.suggest(q, ctrl.signal);
        const next: Suggestion[] = [
          ...data.categories.map((c) => ({
            kind: 'category' as const,
            slug: c.slug,
            name: c.name,
            href: c.section ? `/shop/${c.section}?category=${encodeURIComponent(c.slug)}` : `/shop/search?category=${encodeURIComponent(c.slug)}`,
          })),
          ...data.products.map((p) => ({ kind: 'product' as const, product: p, href: productHref(p.slug) })),
          { kind: 'all' as const, name: q, href: `/shop/search?q=${encodeURIComponent(q)}` },
        ];
        setItems(next);
        setActive(-1);
      } catch {
        /* aborted or offline: keep previous suggestions */
      } finally {
        setLoading(false);
      }
    }, 200);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [value]);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  const go = (href: string) => {
    setOpen(false);
    onNavigate?.();
    router.push(href);
  };

  const submit = () => {
    const q = value.trim();
    if (active >= 0 && items[active]) return go(items[active].href);
    if (!q) return;
    track.search(q);
    go(`/shop/search?q=${encodeURIComponent(q)}`);
  };

  const showList = open && value.trim().length >= 2 && items.length > 0;

  return (
    <div ref={boxRef} className={cn('relative', className)}>
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label htmlFor={`${listId}-input`} className="sr-only">
          Search products
        </label>
        <div className="flex h-12 items-center rounded-full border border-line bg-surface pl-1 transition-colors focus-within:border-brand-500 focus-within:bg-white focus-within:ring-4 focus-within:ring-brand-100">
          <Icon name="search" className="ml-3 h-5 w-5 shrink-0 text-ink-subtle" />
          <input
            id={`${listId}-input`}
            type="search"
            role="combobox"
            aria-expanded={showList}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 ? `${listId}-opt-${active}` : undefined}
            autoComplete="off"
            enterKeyHint="search"
            autoFocus={autoFocus}
            placeholder="Search solar kits, fridges, phones…"
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault();
                setOpen(true);
                setActive((a) => Math.min(items.length - 1, a + 1));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setActive((a) => Math.max(-1, a - 1));
              } else if (e.key === 'Escape') {
                setOpen(false);
                setActive(-1);
              }
            }}
            className="h-full w-full min-w-0 bg-transparent px-3 text-[16px] outline-none placeholder:text-ink-subtle sm:text-sm"
          />
          {loading && <span className="mr-3 h-4 w-4 animate-spin rounded-full border-2 border-brand-200 border-t-brand-600" aria-hidden />}
          <button
            type="submit"
            className="mr-1 hidden h-10 shrink-0 items-center rounded-full bg-brand-600 px-5 text-sm font-semibold text-white transition-colors hover:bg-brand-700 sm:inline-flex"
          >
            Search
          </button>
        </div>
      </form>

      {showList && (
        <ul id={listId} role="listbox" className="absolute left-0 right-0 top-full z-40 mt-2 max-h-[70vh] overflow-y-auto rounded-2xl border border-line bg-white py-2 shadow-xl">
          {items.map((item, i) => (
            <li
              key={`${item.kind}-${i}`}
              id={`${listId}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={cn('cursor-pointer', i === active && 'bg-brand-50')}
              onMouseEnter={() => setActive(i)}
              onMouseDown={(e) => {
                e.preventDefault();
                go(item.href);
              }}
            >
              {item.kind === 'category' && (
                <span className="flex items-center gap-3 px-4 py-2 text-sm">
                  <Icon name="filter" className="h-4 w-4 text-ink-subtle" />
                  <span>
                    <span className="font-semibold">{item.name}</span> <span className="text-ink-subtle">· category</span>
                  </span>
                </span>
              )}
              {item.kind === 'product' && (
                <span className="flex items-center gap-3 px-4 py-2">
                  <span className="relative h-11 w-11 shrink-0 overflow-hidden rounded-lg bg-surface">
                    {item.product.image && <Image src={item.product.image.url} alt="" fill sizes="44px" className="object-contain" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{item.product.name}</span>
                    <span className="text-xs text-ink-subtle">{formatMoney(item.product.price, item.product.currency)}</span>
                  </span>
                </span>
              )}
              {item.kind === 'all' && (
                <span className="flex items-center gap-3 border-t border-line px-4 py-2.5 text-sm font-semibold text-brand-700">
                  <Icon name="search" className="h-4 w-4" />
                  See all results for “{item.name}”
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      <noscript>
        <Link href="/shop/search">Search</Link>
      </noscript>
    </div>
  );
}
