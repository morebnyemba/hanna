'use client';

import Link from 'next/link';
import { RecentlyViewed } from '../_product/RecentlyViewed';
import { SECTIONS } from '../_lib/sections';
import { whatsappLink } from '../_lib/format';
import { useCart } from '../_lib/stores';
import { CartLines, CartTotals, CouponForm } from '../_shell/CartLines';
import { ButtonLink } from '../_ui/Button';
import { Icon, WhatsAppIcon } from '../_ui/Icon';

export function CartPageView() {
  const cart = useCart((s) => s.cart);
  const loaded = useCart((s) => s.loaded);
  const empty = !cart || cart.items.length === 0;

  if (!loaded) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8" aria-busy>
        <div className="h-8 w-48 animate-pulse rounded bg-surface" />
        <div className="mt-6 h-64 animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  if (empty) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 text-center">
        <Icon name="cart" className="mx-auto h-12 w-12 text-ink-subtle" />
        <h1 className="mt-4 text-2xl font-bold">Your cart is empty</h1>
        <p className="mt-2 text-ink-muted">Browse a department to get started.</p>
        <ul className="mx-auto mt-6 grid max-w-md grid-cols-2 gap-2 sm:grid-cols-3">
          {SECTIONS.map((s) => (
            <li key={s.key}>
              <Link href={`/shop/${s.key}`} className="flex h-11 items-center justify-center rounded-xl border border-line text-sm font-medium hover:bg-surface">
                {s.name}
              </Link>
            </li>
          ))}
        </ul>
        <div className="mt-10 text-left">
          <RecentlyViewed />
        </div>
      </div>
    );
  }

  const summary = cart.items.map((l) => `• ${l.quantity} × ${l.name}${l.variant_name ? ` (${l.variant_name})` : ''}`).join('\n');
  const wa = whatsappLink(`Hi Hanna, I'd like to order:\n${summary}`);

  return (
    <div className="mx-auto max-w-7xl px-4 py-8">
      <h1 className="text-2xl font-extrabold sm:text-3xl">Your cart</h1>
      <div className="mt-6 grid gap-8 lg:grid-cols-[1fr_380px]">
        <div className="rounded-2xl border border-line px-4 sm:px-6">
          <CartLines cart={cart} />
        </div>
        <aside className="h-fit space-y-4 rounded-2xl bg-surface p-5 lg:sticky lg:top-24" aria-label="Order summary">
          <h2 className="text-lg font-bold">Order summary</h2>
          <CouponForm />
          <CartTotals cart={cart} deliveryNote="Calculated at checkout" />
          <ButtonLink href="/shop/checkout" size="lg" block aria-disabled={!cart.can_checkout} className={cart.can_checkout ? '' : 'pointer-events-none opacity-60'}>
            <Icon name="lock" className="h-4 w-4" /> Checkout
          </ButtonLink>
          {!cart.can_checkout && <p className="text-center text-xs text-danger">Fix the items marked in your cart to continue.</p>}
          {wa && (
            <ButtonLink href={wa} variant="whatsapp" block>
              <WhatsAppIcon /> Order on WhatsApp instead
            </ButtonLink>
          )}
          <p className="text-center text-xs text-ink-muted">Pay with EcoCash, InnBucks, O’mari or Telecash.</p>
        </aside>
      </div>
    </div>
  );
}
