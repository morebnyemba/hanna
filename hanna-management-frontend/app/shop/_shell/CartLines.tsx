'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useState } from 'react';
import { cn } from '@/lib/utils';
import { formatMoney, productHref } from '../_lib/format';
import { useCart } from '../_lib/stores';
import type { Cart } from '../_lib/types';
import { Button } from '../_ui/Button';
import { Icon } from '../_ui/Icon';

export function QuantityStepper({
  value,
  max,
  onChange,
  disabled,
  label,
}: {
  value: number;
  max: number;
  onChange: (v: number) => void;
  disabled?: boolean;
  label: string;
}) {
  return (
    <div className="inline-flex h-10 items-center rounded-xl border border-line" role="group" aria-label={`Quantity for ${label}`}>
      <button
        type="button"
        className="flex h-10 w-10 items-center justify-center rounded-l-xl hover:bg-surface disabled:opacity-40"
        onClick={() => onChange(value - 1)}
        disabled={disabled || value <= 1}
        aria-label="Decrease quantity"
      >
        <Icon name="minus" className="h-4 w-4" />
      </button>
      <span className="w-8 text-center text-sm font-semibold tabular-nums" aria-live="polite">
        {value}
      </span>
      <button
        type="button"
        className="flex h-10 w-10 items-center justify-center rounded-r-xl hover:bg-surface disabled:opacity-40"
        onClick={() => onChange(value + 1)}
        disabled={disabled || value >= max}
        aria-label="Increase quantity"
      >
        <Icon name="plus" className="h-4 w-4" />
      </button>
    </div>
  );
}

export function CartLines({ cart, compact = false, onNavigate }: { cart: Cart; compact?: boolean; onNavigate?: () => void }) {
  const setQuantity = useCart((s) => s.setQuantity);
  const remove = useCart((s) => s.remove);
  const pending = useCart((s) => s.pending);
  return (
    <ul className="divide-y divide-line">
      {cart.items.map((line) => {
        const busy = pending.has(`l${line.id}`);
        return (
          <li key={line.id} className={cn('flex gap-3 py-4', busy && 'opacity-70')}>
            <Link href={productHref(line.slug)} onClick={onNavigate} className={cn('relative shrink-0 overflow-hidden rounded-xl bg-surface', compact ? 'h-20 w-20' : 'h-24 w-24')}>
              {line.image ? (
                <Image src={line.image} alt={line.name} fill sizes="96px" className="object-contain p-1" />
              ) : (
                <span className="flex h-full items-center justify-center text-xs text-ink-subtle">No image</span>
              )}
            </Link>
            <div className="flex min-w-0 flex-1 flex-col">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <Link href={productHref(line.slug)} onClick={onNavigate} className="line-clamp-2 text-sm font-semibold hover:text-brand-700">
                    {line.name}
                  </Link>
                  {line.variant_name && <p className="text-xs text-ink-subtle">{line.variant_name}</p>}
                  <p className="text-xs text-ink-subtle">{formatMoney(line.unit_price, cart.currency)} each</p>
                </div>
                <p className="shrink-0 text-sm font-bold tabular-nums">{formatMoney(line.line_total, cart.currency)}</p>
              </div>
              {line.issue && (
                <p className="mt-1 flex items-center gap-1 text-xs font-medium text-danger" role="alert">
                  <Icon name="info" className="h-4 w-4" /> {line.issue}
                </p>
              )}
              <div className="mt-auto flex items-center justify-between pt-2">
                <QuantityStepper
                  value={line.quantity}
                  max={Math.max(line.max_quantity, 1)}
                  onChange={(v) => setQuantity(line, v)}
                  disabled={busy}
                  label={line.name}
                />
                <button type="button" onClick={() => remove(line)} className="inline-flex h-10 items-center gap-1 rounded-lg px-2 text-xs font-medium text-ink-subtle hover:text-danger" aria-label={`Remove ${line.name}`}>
                  <Icon name="trash" className="h-4 w-4" /> Remove
                </button>
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function CouponForm() {
  const coupon = useCart((s) => s.cart?.coupon);
  const apply = useCart((s) => s.applyCoupon);
  const removeCoupon = useCart((s) => s.removeCoupon);
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (coupon) {
    return (
      <div className="flex items-center justify-between rounded-xl bg-green-50 px-3 py-2 text-sm">
        <span>
          Code <strong>{coupon.code}</strong> applied
        </span>
        <button type="button" className="font-semibold text-ink-muted hover:text-danger" onClick={removeCoupon}>
          Remove
        </button>
      </div>
    );
  }
  if (!open) {
    return (
      <button type="button" className="text-sm font-semibold text-brand-700 hover:underline" onClick={() => setOpen(true)}>
        Have a promo code?
      </button>
    );
  }
  return (
    <form
      className="space-y-1"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!code.trim()) return;
        setBusy(true);
        setError(await apply(code.trim()));
        setBusy(false);
      }}
    >
      <label htmlFor="promo" className="text-sm font-medium">
        Promo code
      </label>
      <div className="flex gap-2">
        <input
          id="promo"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          autoCapitalize="characters"
          className="h-11 min-w-0 flex-1 rounded-xl border border-line px-3 text-[16px] uppercase sm:text-sm"
          aria-invalid={Boolean(error)}
          aria-describedby={error ? 'promo-error' : undefined}
        />
        <Button type="submit" variant="secondary" disabled={busy}>
          Apply
        </Button>
      </div>
      {error && (
        <p id="promo-error" className="text-xs text-danger">
          {error}
        </p>
      )}
    </form>
  );
}

export function CartTotals({ cart, deliveryFee, deliveryNote }: { cart: Cart; deliveryFee?: string | null; deliveryNote?: string }) {
  const total = Number(cart.total) + (deliveryFee ? Number(deliveryFee) : 0);
  return (
    <dl className="space-y-2 text-sm">
      <div className="flex justify-between">
        <dt className="text-ink-muted">Subtotal ({cart.item_count} {cart.item_count === 1 ? 'item' : 'items'})</dt>
        <dd className="tabular-nums">{formatMoney(cart.subtotal, cart.currency)}</dd>
      </div>
      {Number(cart.discount) > 0 && (
        <div className="flex justify-between text-success">
          <dt>Discount</dt>
          <dd className="tabular-nums">−{formatMoney(cart.discount, cart.currency)}</dd>
        </div>
      )}
      <div className="flex justify-between">
        <dt className="text-ink-muted">Delivery</dt>
        <dd className="tabular-nums">{deliveryFee == null ? <span className="text-ink-subtle">{deliveryNote || 'Calculated at checkout'}</span> : Number(deliveryFee) === 0 ? 'Free' : formatMoney(deliveryFee, cart.currency)}</dd>
      </div>
      <div className="flex justify-between border-t border-line pt-2 text-base font-bold">
        <dt>Total</dt>
        <dd className="tabular-nums">{formatMoney(total, cart.currency)}</dd>
      </div>
    </dl>
  );
}
