'use client';

import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Suspense, useState } from 'react';
import { cn } from '@/lib/utils';
import { formatMoney, whatsappLink } from '../_lib/format';
import { SECTIONS } from '../_lib/sections';
import { useCart } from '../_lib/stores';
import type { SectionSummary } from '../_lib/types';
import { useScrolled } from '../_lib/useClient';
import { Icon, WhatsAppIcon } from '../_ui/Icon';
import { Sheet } from '../_ui/Sheet';
import { SearchBox } from './SearchBox';

function Logo() {
  return (
    <Link href="/shop" className="group flex shrink-0 items-center gap-2.5 rounded-xl" aria-label="Hanna Shop home">
      <span className="relative flex h-10 w-10 items-center justify-center overflow-hidden rounded-xl bg-gradient-to-br from-brand-500 to-brand-700 text-white shadow-sm shadow-brand-600/30">
        <Icon name="sun" className="absolute -right-2 -top-2 h-6 w-6 text-amber-300/70" />
        <span className="relative text-xl font-black leading-none">H</span>
      </span>
      <span className="leading-none">
        <span className="block text-xl font-extrabold tracking-tight text-ink">Hanna</span>
        <span className="mt-0.5 hidden text-[11px] font-medium uppercase tracking-[0.14em] text-ink-subtle sm:block">Solar · Tech · Home</span>
      </span>
    </Link>
  );
}

function CartButton() {
  const count = useCart((s) => s.cart?.item_count ?? 0);
  const total = useCart((s) => s.cart?.total);
  const currency = useCart((s) => s.cart?.currency);
  const setOpen = useCart((s) => s.setOpen);
  return (
    <button
      type="button"
      onClick={() => setOpen(true)}
      className="relative inline-flex h-11 items-center gap-3.5 rounded-xl px-2.5 text-ink transition-colors hover:bg-surface lg:pr-3"
      aria-label={`Cart, ${count} ${count === 1 ? 'item' : 'items'}`}
    >
      <span className="relative">
        <Icon name="cart" className="h-6 w-6" />
        {count > 0 && (
          <span className="absolute -right-2 -top-2 flex h-5 min-w-5 items-center justify-center rounded-full bg-brand-600 px-1 text-[11px] font-bold text-white ring-2 ring-white" aria-hidden>
            {count > 99 ? '99+' : count}
          </span>
        )}
      </span>
      <span className="hidden text-left leading-tight lg:block" aria-hidden>
        <span className="block text-[11px] text-ink-subtle">Cart</span>
        <span className="block text-sm font-bold">{count > 0 ? formatMoney(total, currency) : 'Empty'}</span>
      </span>
    </button>
  );
}

/** Slim, non-sticky utility row: payment, help and order tools. Scrolls away so the sticky bar stays compact. */
function UtilityBar({ help }: { help: string | null }) {
  return (
    <div className="hidden bg-ink text-white/80 md:block">
      <div className="mx-auto flex h-9 max-w-7xl items-center gap-6 px-4 text-xs">
        <span className="inline-flex items-center gap-1.5">
          <Icon name="shield" className="h-3.5 w-3.5 text-emerald-300" /> Warranty on every product
        </span>
        <span className="hidden items-center gap-1.5 lg:inline-flex">
          <Icon name="lock" className="h-3.5 w-3.5 text-emerald-300" /> Pay with EcoCash, InnBucks, O&apos;mari or Telecash
        </span>
        <nav aria-label="Shop tools" className="ml-auto flex items-center gap-5">
          <Link href="/shop/track-order" className="inline-flex items-center gap-1.5 hover:text-white">
            <Icon name="package" className="h-3.5 w-3.5" /> Track order
          </Link>
          <Link href="/shop/solar-calculator" className="inline-flex items-center gap-1.5 hover:text-white">
            <Icon name="calculator" className="h-3.5 w-3.5" /> Solar calculator
          </Link>
          {help && (
            <a href={help} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 font-semibold text-emerald-300 hover:text-emerald-200">
              <WhatsAppIcon className="h-3.5 w-3.5" /> Order on WhatsApp
            </a>
          )}
        </nav>
      </div>
    </div>
  );
}

export function ShopHeader({ sections }: { sections: SectionSummary[] }) {
  const pathname = usePathname() || '';
  const [menuOpen, setMenuOpen] = useState(false);
  const scrolled = useScrolled();
  const help = whatsappLink('Hi Hanna, I need help with the online shop.');
  const counts = new Map(sections.map((s) => [s.key, s]));
  const close = () => setMenuOpen(false);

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
    <>
      <UtilityBar help={help} />
      <header className={cn('sticky top-0 z-30 border-b bg-white/95 backdrop-blur transition-shadow', scrolled ? 'border-line shadow-md shadow-ink/5' : 'border-line')}>
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-2 px-4 lg:h-[72px] lg:gap-8">
          <button
            type="button"
            className="-ml-2 inline-flex h-11 w-11 items-center justify-center rounded-xl hover:bg-surface lg:hidden"
            onClick={() => setMenuOpen(true)}
            aria-label="Open menu"
          >
            <Icon name="menu" className="h-6 w-6" />
          </button>
          <Logo />
          <Suspense fallback={<div className="hidden h-12 flex-1 lg:block" />}>
            <SearchBox className="hidden max-w-2xl flex-1 lg:block" />
          </Suspense>
          <div className="ml-auto flex items-center gap-1 lg:gap-2">
            {help && (
              <a
                href={help}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="Chat with us on WhatsApp"
                className="inline-flex h-11 items-center gap-2 rounded-xl px-2.5 text-whatsapp transition-colors hover:bg-green-50"
              >
                <WhatsAppIcon className="h-6 w-6" />
                <span className="hidden text-left leading-tight xl:block" aria-hidden>
                  <span className="block text-[11px] text-ink-subtle">Need help?</span>
                  <span className="block text-sm font-bold text-ink">Chat with us</span>
                </span>
              </a>
            )}
            <CartButton />
          </div>
        </div>
        <div className="px-4 pb-3 lg:hidden">
          <Suspense fallback={<div className="h-12" />}>
            <SearchBox />
          </Suspense>
        </div>

        <nav aria-label="Departments" className="hidden border-t border-line lg:block">
          <ul className="mx-auto flex max-w-7xl items-center gap-0.5 px-2">
            {SECTIONS.map((s, i) => {
              const summary = counts.get(s.key);
              const active = pathname.startsWith(`/shop/${s.key}`);
              const hasMenu = Boolean(summary?.categories.length || s.collections);
              return (
                <li key={s.key} className="group relative">
                  <Link
                    href={`/shop/${s.key}`}
                    className={cn(
                      'relative flex h-12 items-center gap-2 rounded-lg px-3 text-sm font-semibold transition-colors hover:text-brand-700',
                      'after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-full after:transition-colors',
                      active ? 'text-brand-700 after:bg-brand-600' : 'text-ink after:bg-transparent group-hover:after:bg-brand-200',
                    )}
                    aria-current={active ? 'page' : undefined}
                  >
                    <span className={cn('flex h-7 w-7 items-center justify-center rounded-lg', s.accent.soft, s.accent.text)}>
                      <Icon name={s.icon} className="h-4 w-4" />
                    </span>
                    {s.name}
                    {hasMenu && <Icon name="chevronDown" className="h-4 w-4 opacity-50 transition-transform group-hover:rotate-180" />}
                  </Link>
                  {hasMenu && (
                    <div className={cn('invisible absolute top-full z-40 w-[34rem]', i >= 3 ? 'right-0' : 'left-0', ' translate-y-1 opacity-0 transition group-focus-within:visible group-focus-within:translate-y-0 group-focus-within:opacity-100 group-hover:visible group-hover:translate-y-0 group-hover:opacity-100')}>
                      <div className="mt-px grid grid-cols-[1fr_13rem] overflow-hidden rounded-2xl border border-line bg-white shadow-2xl shadow-ink/10">
                        <div className="p-3">
                          <p className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">Browse {s.name}</p>
                          <ul>
                            {(s.collections || []).map((c) => (
                              <li key={c.key}>
                                <Link href={`/shop/${s.key}/${c.key}`} className="flex rounded-lg px-2 py-2 text-sm font-medium hover:bg-surface hover:text-brand-700">
                                  {c.name}
                                </Link>
                              </li>
                            ))}
                            {(summary?.categories || []).slice(0, 8).map((c) => (
                              <li key={c.slug}>
                                <Link href={`/shop/${s.key}?category=${encodeURIComponent(c.slug)}`} className="flex justify-between rounded-lg px-2 py-2 text-sm hover:bg-surface hover:text-brand-700">
                                  <span>{c.name}</span>
                                  <span className="text-ink-subtle">{c.count}</span>
                                </Link>
                              </li>
                            ))}
                          </ul>
                        </div>
                        <Link href={`/shop/${s.key}`} className="group/tile relative flex min-h-56 flex-col justify-end overflow-hidden p-4 text-white">
                          <Image src={s.photo} alt="" fill sizes="208px" className="object-cover transition-transform duration-500 group-hover/tile:scale-105" />
                          <span className="absolute inset-0 bg-gradient-to-t from-ink/90 via-ink/40 to-transparent" aria-hidden />
                          <span className="relative text-sm font-semibold leading-snug">{s.tagline}</span>
                          <span className="relative mt-2 inline-flex items-center gap-1 text-sm font-bold">
                            Shop all{summary?.count ? ` ${summary.count}` : ''} <Icon name="arrowRight" className="h-4 w-4" />
                          </span>
                        </Link>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
            <li>
              <Link href="/shop/search?on_sale=1" className="flex h-12 items-center gap-2 rounded-lg px-3 text-sm font-bold text-sale">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-red-50">
                  <Icon name="tag" className="h-4 w-4" />
                </span>
                Deals
              </Link>
            </li>
          </ul>
        </nav>

        <Sheet open={menuOpen} onOpenChange={setMenuOpen} side="left" title="Menu">
          <nav aria-label="Departments" className="p-3">
            <p className="px-1 pb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">Shop by department</p>
            <ul className="space-y-1">
              {SECTIONS.map((s) => (
                <li key={s.key}>
                  <Link href={`/shop/${s.key}`} onClick={close} className="flex items-center gap-3 rounded-xl p-2 hover:bg-surface">
                    <span className="relative h-12 w-12 shrink-0 overflow-hidden rounded-xl bg-surface">
                      <Image src={s.photo} alt="" fill sizes="48px" className="object-cover" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold">{s.name}</span>
                      <span className="block truncate text-xs text-ink-subtle">{s.tagline}</span>
                    </span>
                    <Icon name="chevronRight" className="h-5 w-5 text-ink-subtle" />
                  </Link>
                </li>
              ))}
              <li>
                <Link href="/shop/search?on_sale=1" onClick={close} className="flex items-center gap-3 rounded-xl p-2 font-bold text-sale hover:bg-surface">
                  <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-red-50">
                    <Icon name="tag" className="h-5 w-5" />
                  </span>
                  Deals
                </Link>
              </li>
            </ul>
            <hr className="my-3 border-line" />
            <ul className="grid grid-cols-2 gap-2 text-sm">
              <li>
                <Link href="/shop/track-order" onClick={close} className="flex h-full flex-col gap-1.5 rounded-xl border border-line p-3 font-medium hover:bg-surface">
                  <Icon name="package" className="h-5 w-5 text-brand-600" /> Track an order
                </Link>
              </li>
              <li>
                <Link href="/shop/solar-calculator" onClick={close} className="flex h-full flex-col gap-1.5 rounded-xl border border-line p-3 font-medium hover:bg-surface">
                  <Icon name="calculator" className="h-5 w-5 text-brand-600" /> Solar calculator
                </Link>
              </li>
            </ul>
            {help && (
              <a href={help} target="_blank" rel="noopener noreferrer" className="mt-3 flex h-12 items-center justify-center gap-2 rounded-xl bg-whatsapp font-semibold text-white">
                <WhatsAppIcon /> Chat with us on WhatsApp
              </a>
            )}
          </nav>
        </Sheet>
      </header>
    </>
  );
}
