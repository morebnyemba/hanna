'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Suspense, useState } from 'react';
import { cn } from '@/lib/utils';
import { whatsappLink } from '../_lib/format';
import { SECTIONS } from '../_lib/sections';
import { useCart } from '../_lib/stores';
import type { SectionSummary } from '../_lib/types';
import { Icon, WhatsAppIcon } from '../_ui/Icon';
import { Sheet } from '../_ui/Sheet';
import { SearchBox } from './SearchBox';

function Logo() {
  return (
    <Link href="/shop" className="flex shrink-0 items-center gap-2 rounded-lg" aria-label="Hanna Shop home">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-lg font-black text-white">H</span>
      <span className="text-lg font-extrabold tracking-tight text-ink">Hanna</span>
    </Link>
  );
}

function CartButton() {
  const count = useCart((s) => s.cart?.item_count ?? 0);
  const setOpen = useCart((s) => s.setOpen);
  return (
    <button
      type="button"
      onClick={() => setOpen(true)}
      className="relative inline-flex h-11 w-11 items-center justify-center rounded-xl text-ink hover:bg-surface"
      aria-label={`Cart, ${count} ${count === 1 ? 'item' : 'items'}`}
    >
      <Icon name="cart" className="h-6 w-6" />
      {count > 0 && (
        <span className="absolute -right-0.5 -top-0.5 flex h-5 min-w-5 items-center justify-center rounded-full bg-brand-600 px-1 text-[11px] font-bold text-white" aria-hidden>
          {count > 99 ? '99+' : count}
        </span>
      )}
    </button>
  );
}

export function ShopHeader({ sections }: { sections: SectionSummary[] }) {
  const pathname = usePathname() || '';
  const [menuOpen, setMenuOpen] = useState(false);
  const help = whatsappLink('Hi Hanna, I need help with the online shop.');
  const counts = new Map(sections.map((s) => [s.key, s]));

  if (pathname.startsWith('/shop/checkout')) {
    // Enclosed checkout: no navigation to leak attention, just a way back.
    return (
      <header className="sticky top-0 z-30 border-b border-line bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Logo />
          <span className="inline-flex items-center gap-2 text-sm font-medium text-ink-muted">
            <Icon name="lock" className="h-4 w-4 text-success" /> Secure checkout
          </span>
          <Link href="/shop/cart" className="text-sm font-semibold text-brand-700 hover:underline">
            Back to cart
          </Link>
        </div>
      </header>
    );
  }

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-3 px-4 lg:gap-6">
        <button
          type="button"
          className="inline-flex h-11 w-11 items-center justify-center rounded-xl hover:bg-surface lg:hidden"
          onClick={() => setMenuOpen(true)}
          aria-label="Open menu"
        >
          <Icon name="menu" className="h-6 w-6" />
        </button>
        <Logo />
        <Suspense fallback={<div className="hidden h-11 flex-1 lg:block" />}>
          <SearchBox className="hidden flex-1 lg:block" />
        </Suspense>
        <div className="ml-auto flex items-center gap-1">
          {help && (
            <a href={help} target="_blank" rel="noopener noreferrer" className="hidden h-11 items-center gap-2 rounded-xl px-3 text-sm font-semibold text-whatsapp hover:bg-green-50 md:inline-flex">
              <WhatsAppIcon className="h-5 w-5" /> Chat with us
            </a>
          )}
          <Link href="/shop/track-order" className="hidden h-11 items-center rounded-xl px-3 text-sm font-medium text-ink-muted hover:bg-surface md:inline-flex">
            Track order
          </Link>
          <CartButton />
        </div>
      </div>
      <div className="px-4 pb-3 lg:hidden">
        <Suspense fallback={<div className="h-11" />}>
          <SearchBox />
        </Suspense>
      </div>

      <nav aria-label="Departments" className="hidden border-t border-line lg:block">
        <ul className="mx-auto flex max-w-7xl items-center gap-1 px-4">
          {SECTIONS.map((s) => {
            const summary = counts.get(s.key);
            const activeSection = pathname.startsWith(`/shop/${s.key}`);
            return (
              <li key={s.key} className="group relative">
                <Link
                  href={`/shop/${s.key}`}
                  className={cn(
                    'flex h-11 items-center gap-1 rounded-lg px-3 text-sm font-semibold hover:text-brand-700',
                    activeSection ? 'text-brand-700' : 'text-ink',
                  )}
                  aria-current={activeSection ? 'page' : undefined}
                >
                  {s.name}
                  {(summary?.categories.length || s.collections) && <Icon name="chevronDown" className="h-4 w-4 opacity-60" />}
                </Link>
                {(summary?.categories.length || s.collections) && (
                  <div className="invisible absolute left-0 top-full z-40 w-72 translate-y-1 rounded-xl border border-line bg-white p-3 opacity-0 shadow-xl transition group-focus-within:visible group-focus-within:translate-y-0 group-focus-within:opacity-100 group-hover:visible group-hover:translate-y-0 group-hover:opacity-100">
                    <p className="px-2 pb-2 text-xs text-ink-subtle">{s.tagline}</p>
                    <ul>
                      {(s.collections || []).map((c) => (
                        <li key={c.key}>
                          <Link href={`/shop/${s.key}/${c.key}`} className="flex rounded-lg px-2 py-2 text-sm hover:bg-surface">
                            {c.name}
                          </Link>
                        </li>
                      ))}
                      {(summary?.categories || []).slice(0, 8).map((c) => (
                        <li key={c.slug}>
                          <Link href={`/shop/${s.key}?category=${encodeURIComponent(c.slug)}`} className="flex justify-between rounded-lg px-2 py-2 text-sm hover:bg-surface">
                            <span>{c.name}</span>
                            <span className="text-ink-subtle">{c.count}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                    <Link href={`/shop/${s.key}`} className="mt-1 flex items-center gap-1 rounded-lg px-2 py-2 text-sm font-semibold text-brand-700 hover:bg-brand-50">
                      Shop all {s.name}
                      {summary ? ` (${summary.count})` : ''} <Icon name="arrowRight" className="h-4 w-4" />
                    </Link>
                  </div>
                )}
              </li>
            );
          })}
          <li>
            <Link href="/shop/search?on_sale=1" className="flex h-11 items-center rounded-lg px-3 text-sm font-semibold text-sale">
              Deals
            </Link>
          </li>
          <li className="ml-auto">
            <Link href="/shop/solar-calculator" className="flex h-11 items-center rounded-lg px-3 text-sm font-medium text-ink-muted hover:text-brand-700">
              Solar calculator
            </Link>
          </li>
        </ul>
      </nav>

      <Sheet open={menuOpen} onOpenChange={setMenuOpen} side="left" title="Menu">
        <nav aria-label="Departments" className="p-2">
          <ul>
            {SECTIONS.map((s) => (
              <li key={s.key}>
                <Link href={`/shop/${s.key}`} onClick={() => setMenuOpen(false)} className="flex items-center justify-between rounded-xl px-3 py-3.5 text-base font-semibold hover:bg-surface">
                  <span>
                    {s.name}
                    <span className="block text-xs font-normal text-ink-subtle">{s.tagline}</span>
                  </span>
                  <Icon name="chevronRight" className="h-5 w-5 text-ink-subtle" />
                </Link>
              </li>
            ))}
            <li>
              <Link href="/shop/search?on_sale=1" onClick={() => setMenuOpen(false)} className="flex rounded-xl px-3 py-3.5 text-base font-semibold text-sale hover:bg-surface">
                Deals
              </Link>
            </li>
          </ul>
          <hr className="my-2 border-line" />
          <ul className="text-sm">
            <li>
              <Link href="/shop/track-order" onClick={() => setMenuOpen(false)} className="flex rounded-xl px-3 py-3 hover:bg-surface">
                Track an order
              </Link>
            </li>
            <li>
              <Link href="/shop/solar-calculator" onClick={() => setMenuOpen(false)} className="flex rounded-xl px-3 py-3 hover:bg-surface">
                Solar calculator
              </Link>
            </li>
            {help && (
              <li>
                <a href={help} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 rounded-xl px-3 py-3 font-semibold text-whatsapp hover:bg-green-50">
                  <WhatsAppIcon /> Chat with us on WhatsApp
                </a>
              </li>
            )}
          </ul>
        </nav>
      </Sheet>
    </header>
  );
}
