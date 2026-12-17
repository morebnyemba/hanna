'use client';

/**
 * One-page guest checkout. Principles:
 * - Ask only for what fulfilment needs: name + phone always; address only for
 *   delivery; email optional (receipts).
 * - Server is the source of truth for totals (live quote) and stock.
 * - Exactly-once order placement: an Idempotency-Key is created per checkout
 *   attempt and kept in sessionStorage, so double clicks, retries after a
 *   network drop and refreshes return the same order instead of a duplicate.
 * - The draft survives a refresh; nothing sensitive is stored.
 */
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { track } from '../_lib/analytics';
import { shopApi, toApiError } from '../_lib/client';
import { formatMoney, PAY_RESULT_KEY, whatsappLink } from '../_lib/format';
import { useCart } from '../_lib/stores';
import type { CheckoutOptions } from '../_lib/types';
import { Button, ButtonLink } from '../_ui/Button';
import { PaymentLogo } from '../_ui/PaymentLogo';
import { Icon, WhatsAppIcon } from '../_ui/Icon';
import { CouponForm } from '../_shell/CartLines';
import { useIsClient } from '../_lib/useClient';
import { cn } from '@/lib/utils';

const DRAFT_KEY = 'hanna_checkout_draft_v1';
const IDEMPOTENCY_KEY = 'hanna_checkout_key_v1';

type Method = 'delivery' | 'collection';

interface Draft {
  full_name: string;
  phone: string;
  email: string;
  delivery_method: Method;
  delivery_zone_id: number | null;
  pickup_location_id: number | null;
  address: string;
  city: string;
  preferred_delivery_time: string;
  notes: string;
  payment_method: string;
  pay_phone: string;
}

const EMPTY: Draft = {
  full_name: '',
  phone: '',
  email: '',
  delivery_method: 'delivery',
  delivery_zone_id: null,
  pickup_location_id: null,
  address: '',
  city: '',
  preferred_delivery_time: '',
  notes: '',
  payment_method: 'ecocash',
  pay_phone: '',
};

type Quote = Awaited<ReturnType<typeof shopApi.quote>>;

function getIdempotencyKey(): string {
  let key = sessionStorage.getItem(IDEMPOTENCY_KEY);
  if (!key) {
    key = typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    sessionStorage.setItem(IDEMPOTENCY_KEY, key);
  }
  return key;
}

function Field({
  id,
  label,
  error,
  hint,
  optional,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  hint?: string;
  optional?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium">
        {label} {optional && <span className="font-normal text-ink-subtle">(optional)</span>}
      </label>
      <div className="mt-1">{children}</div>
      {hint && !error && (
        <p id={`${id}-hint`} className="mt-1 text-xs text-ink-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="mt-1 text-xs font-medium text-danger" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

const inputClass = (error?: string) =>
  cn(
    'block h-12 w-full rounded-xl border bg-white px-3 text-base outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-200',
    error ? 'border-danger' : 'border-line',
  );

function RadioCard({
  name,
  checked,
  onChange,
  title,
  detail,
  aside,
}: {
  name: string;
  checked: boolean;
  onChange: () => void;
  title: string;
  detail?: string;
  aside?: string;
}) {
  return (
    <label
      className={cn(
        'flex cursor-pointer items-start gap-3 rounded-xl border p-4 transition',
        checked ? 'border-brand-500 bg-brand-50 ring-1 ring-brand-500' : 'border-line hover:border-brand-300',
      )}
    >
      <input type="radio" name={name} checked={checked} onChange={onChange} className="mt-1 h-4 w-4 accent-brand-600" />
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{title}</span>
        {detail && <span className="mt-0.5 block whitespace-pre-line text-sm text-ink-muted">{detail}</span>}
      </span>
      {aside && <span className="shrink-0 text-sm font-semibold tabular-nums">{aside}</span>}
    </label>
  );
}

function readDraft(): Draft {
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY) || localStorage.getItem(DRAFT_KEY);
    return raw ? { ...EMPTY, ...JSON.parse(raw) } : EMPTY;
  } catch {
    return EMPTY;
  }
}

function CheckoutSkeleton() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-8" aria-busy>
      <div className="h-8 w-40 animate-pulse rounded bg-surface" />
      <div className="mt-6 grid gap-8 lg:grid-cols-[1fr_380px]">
        <div className="h-96 animate-pulse rounded-2xl bg-surface" />
        <div className="h-64 animate-pulse rounded-2xl bg-surface" />
      </div>
    </div>
  );
}

/** Checkout depends on the browser cart and saved draft, so it renders client-side only. */
export function CheckoutForm() {
  return useIsClient() ? <CheckoutFormInner /> : <CheckoutSkeleton />;
}

function CheckoutFormInner() {
  const router = useRouter();
  const cart = useCart((s) => s.cart);
  const loaded = useCart((s) => s.loaded);
  const reloadCart = useCart((s) => s.load);
  const [options, setOptions] = useState<CheckoutOptions | null>(null);
  const [optionsError, setOptionsError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft>(readDraft);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [differentPayPhone, setDifferentPayPhone] = useState(false);
  const began = useRef(false);
  const errorRef = useRef<HTMLDivElement>(null);

  // Persist draft. Contact details go to localStorage so returning customers
  // don't retype them; everything else is per-session.
  useEffect(() => {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    localStorage.setItem(
      DRAFT_KEY,
      JSON.stringify({ full_name: draft.full_name, phone: draft.phone, email: draft.email, address: draft.address, city: draft.city }),
    );
  }, [draft]);

  useEffect(() => {
    shopApi
      .checkoutOptions()
      .then((o) => {
        setOptions(o);
        setDraft((d) => {
          const next = { ...d };
          if (!o.pickup_locations.length) next.delivery_method = 'delivery';
          if (next.delivery_zone_id && !o.delivery_zones.some((z) => z.id === next.delivery_zone_id)) next.delivery_zone_id = null;
          if (!next.delivery_zone_id && o.delivery_zones.length === 1) next.delivery_zone_id = o.delivery_zones[0].id;
          if (next.pickup_location_id && !o.pickup_locations.some((p) => p.id === next.pickup_location_id)) next.pickup_location_id = null;
          if (!next.pickup_location_id && o.pickup_locations.length === 1) next.pickup_location_id = o.pickup_locations[0].id;
          if (!o.payment_methods.some((m) => m.key === next.payment_method)) next.payment_method = o.payment_methods[0]?.key || 'ecocash';
          return next;
        });
      })
      .catch((err) => setOptionsError(toApiError(err, 'Could not load delivery options.').message));
  }, []);

  const lines = useMemo(
    () =>
      (cart?.items || []).map((l) => ({
        id: l.product_id,
        name: l.name,
        price: l.unit_price,
        quantity: l.quantity,
        brand: l.brand,
        category: l.category,
        variant: l.variant_name,
      })),
    [cart],
  );

  useEffect(() => {
    if (cart && cart.items.length && !began.current) {
      began.current = true;
      track.beginCheckout(lines, cart.currency);
    }
  }, [cart, lines]);

  // Live server quote whenever fulfilment or cart contents change.
  const cartSignature = cart ? `${cart.subtotal}|${cart.discount}|${cart.coupon?.code || ''}` : '';
  useEffect(() => {
    if (!cart?.items.length) return;
    let cancelled = false;
    shopApi
      .quote({ delivery_method: draft.delivery_method, delivery_zone_id: draft.delivery_method === 'delivery' ? draft.delivery_zone_id : null })
      .then((q) => !cancelled && setQuote(q))
      .catch(() => !cancelled && setQuote(null));
    return () => {
      cancelled = true;
    };
  }, [draft.delivery_method, draft.delivery_zone_id, cartSignature, cart?.items.length]);

  const set = useCallback(<K extends keyof Draft>(key: K, value: Draft[K]) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setErrors((e) => {
      if (!e[key as string]) return e;
      const next = { ...e };
      delete next[key as string];
      return next;
    });
  }, []);

  function validate(): Record<string, string> {
    const e: Record<string, string> = {};
    if (draft.full_name.trim().length < 2) e.full_name = 'Enter your full name.';
    if (draft.phone.replace(/\D/g, '').length < 9) e.phone = 'Enter a valid phone number, e.g. 077 123 4567.';
    if (draft.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(draft.email)) e.email = 'Enter a valid email or leave it blank.';
    if (draft.delivery_method === 'delivery') {
      if (options?.delivery_zones.length && !draft.delivery_zone_id) e.delivery_zone_id = 'Choose a delivery area.';
      if (!draft.address.trim()) e.address = 'Enter a delivery address.';
    } else if (!draft.pickup_location_id) {
      e.pickup_location_id = 'Choose a collection point.';
    }
    if (differentPayPhone && draft.pay_phone.replace(/\D/g, '').length < 9) e.pay_phone = 'Enter the wallet number to charge.';
    return e;
  }

  async function onSubmit(ev: FormEvent) {
    ev.preventDefault();
    if (submitting || !cart) return;
    const found = validate();
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length) {
      const first = Object.keys(found)[0];
      document.getElementById(`co-${first}`)?.focus();
      return;
    }
    setSubmitting(true);
    track.addPaymentInfo(draft.payment_method, lines, cart.currency);
    try {
      const body = {
        full_name: draft.full_name,
        phone: draft.phone,
        email: draft.email,
        delivery_method: draft.delivery_method,
        delivery_zone_id: draft.delivery_method === 'delivery' ? draft.delivery_zone_id : null,
        pickup_location_id: draft.delivery_method === 'collection' ? draft.pickup_location_id : null,
        address: draft.delivery_method === 'delivery' ? draft.address : '',
        city: draft.delivery_method === 'delivery' ? draft.city : '',
        preferred_delivery_time: draft.preferred_delivery_time,
        notes: draft.notes,
      };
      const placed = await shopApi.checkout(body, getIdempotencyKey());
      // The order exists now; a new attempt must get a new key.
      sessionStorage.removeItem(IDEMPOTENCY_KEY);
      const payPhone = differentPayPhone ? draft.pay_phone : draft.phone;
      let payResult: unknown = null;
      try {
        payResult = await shopApi.pay(placed.order_number, {
          token: placed.order_token,
          method: draft.payment_method,
          phone: payPhone,
          email: draft.email || undefined,
        });
      } catch (err) {
        payResult = { error: toApiError(err, 'We could not start the payment. You can try again below.').message };
      }
      sessionStorage.setItem(
        PAY_RESULT_KEY,
        JSON.stringify({ order: placed.order_number, method: draft.payment_method, phone: payPhone, result: payResult, at: Date.now() }),
      );
      sessionStorage.removeItem(DRAFT_KEY);
      void reloadCart();
      router.replace(`/shop/order/${encodeURIComponent(placed.order_number)}?t=${encodeURIComponent(placed.order_token)}`);
    } catch (err) {
      const apiErr = toApiError(err, 'We could not place your order. Please try again.');
      setErrors(apiErr.fieldErrors);
      setFormError(apiErr.message);
      if (apiErr.status === 409 || apiErr.code === 'stock') void reloadCart();
      setSubmitting(false);
      requestAnimationFrame(() => errorRef.current?.focus());
    }
  }

  if (loaded && (!cart || cart.items.length === 0) && !submitting) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <h1 className="text-2xl font-bold">Your cart is empty</h1>
        <p className="mt-2 text-ink-muted">Add something to your cart to check out.</p>
        <ButtonLink href="/shop" className="mt-6">
          Continue shopping
        </ButtonLink>
        <p className="mt-6 text-sm">
          Already placed an order?{' '}
          <Link href="/shop/track-order" className="font-semibold text-brand-700 underline">
            Track it
          </Link>
        </p>
      </div>
    );
  }

  if (!loaded || !cart) return <CheckoutSkeleton />;

  const zones = options?.delivery_zones || [];
  const pickups = options?.pickup_locations || [];
  const selectedZone = zones.find((z) => z.id === draft.delivery_zone_id);
  const deliveryLabel = !quote
    ? '—'
    : !quote.delivery_priced
      ? 'To be confirmed'
      : Number(quote.delivery_fee) === 0
        ? 'Free'
        : formatMoney(quote.delivery_fee, quote.currency);
  const total = quote ? quote.total : cart.total;
  const methodName = options?.payment_methods.find((m) => m.key === draft.payment_method)?.name || 'mobile money';
  const wa = whatsappLink(
    `Hi Hanna, I'd like to order:\n${cart.items.map((l) => `• ${l.quantity} × ${l.name}${l.variant_name ? ` (${l.variant_name})` : ''}`).join('\n')}`,
  );

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:py-8">
      <h1 className="text-2xl font-extrabold sm:text-3xl">Checkout</h1>
      <p className="mt-1 text-sm text-ink-muted">
        Guest checkout. No account needed. Items are reserved for {options?.stock_hold_minutes ?? 30} minutes while you pay.
      </p>

      <form onSubmit={onSubmit} noValidate className="mt-6 grid gap-8 lg:grid-cols-[1fr_380px]">
        <div className="space-y-8">
          {formError && (
            <div ref={errorRef} tabIndex={-1} role="alert" className="rounded-xl border border-danger/30 bg-red-50 p-4 text-sm text-danger outline-none">
              {formError}{' '}
              {(cart.items.some((l) => l.issue) || /stock|available/i.test(formError)) && (
                <Link href="/shop/cart" className="font-semibold underline">
                  Review cart
                </Link>
              )}
            </div>
          )}

          <fieldset className="space-y-4">
            <legend className="text-lg font-bold">1. Your details</legend>
            <Field id="co-full_name" label="Full name" error={errors.full_name}>
              <input
                id="co-full_name"
                autoComplete="name"
                className={inputClass(errors.full_name)}
                value={draft.full_name}
                onChange={(e) => set('full_name', e.target.value)}
                aria-invalid={!!errors.full_name}
                aria-describedby={errors.full_name ? 'co-full_name-error' : undefined}
                required
              />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="co-phone" label="Phone (WhatsApp)" error={errors.phone} hint="We’ll send order updates here.">
                <input
                  id="co-phone"
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  placeholder="077 123 4567"
                  className={inputClass(errors.phone)}
                  value={draft.phone}
                  onChange={(e) => set('phone', e.target.value)}
                  aria-invalid={!!errors.phone}
                  aria-describedby={errors.phone ? 'co-phone-error' : 'co-phone-hint'}
                  required
                />
              </Field>
              <Field id="co-email" label="Email" optional error={errors.email} hint="For your receipt.">
                <input
                  id="co-email"
                  type="email"
                  inputMode="email"
                  autoComplete="email"
                  className={inputClass(errors.email)}
                  value={draft.email}
                  onChange={(e) => set('email', e.target.value)}
                  aria-invalid={!!errors.email}
                  aria-describedby={errors.email ? 'co-email-error' : 'co-email-hint'}
                />
              </Field>
            </div>
          </fieldset>

          <fieldset className="space-y-4">
            <legend className="text-lg font-bold">2. Delivery or collection</legend>
            {optionsError && <p className="text-sm text-danger">{optionsError}</p>}
            {pickups.length > 0 && (
              <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Fulfilment">
                {(['delivery', 'collection'] as Method[]).map((m) => (
                  <button
                    key={m}
                    type="button"
                    role="radio"
                    aria-checked={draft.delivery_method === m}
                    onClick={() => set('delivery_method', m)}
                    className={cn(
                      'flex h-12 items-center justify-center gap-2 rounded-xl border text-sm font-semibold',
                      draft.delivery_method === m ? 'border-brand-500 bg-brand-50 text-brand-800 ring-1 ring-brand-500' : 'border-line',
                    )}
                  >
                    <Icon name={m === 'delivery' ? 'truck' : 'store'} className="h-4 w-4" />
                    {m === 'delivery' ? 'Deliver to me' : 'Collect in store'}
                  </button>
                ))}
              </div>
            )}

            {draft.delivery_method === 'delivery' ? (
              <div className="space-y-4">
                {zones.length > 0 ? (
                  <div id="co-delivery_zone_id" tabIndex={-1} className="space-y-2 outline-none" role="radiogroup" aria-label="Delivery area">
                    {zones.map((z) => (
                      <RadioCard
                        key={z.id}
                        name="zone"
                        checked={draft.delivery_zone_id === z.id}
                        onChange={() => set('delivery_zone_id', z.id)}
                        title={z.name}
                        detail={[z.estimated_days && `Arrives in ${z.estimated_days}`, z.free_over && `Free over ${formatMoney(z.free_over)}`, z.description]
                          .filter(Boolean)
                          .join(' · ')}
                        aside={Number(z.fee) === 0 ? 'Free' : formatMoney(z.fee)}
                      />
                    ))}
                    {errors.delivery_zone_id && (
                      <p className="text-xs font-medium text-danger" role="alert">
                        {errors.delivery_zone_id}
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="flex gap-2 rounded-xl bg-surface p-3 text-sm text-ink-muted">
                    <Icon name="info" className="h-5 w-5 shrink-0" /> We’ll confirm the delivery fee with you on WhatsApp before dispatch.
                  </p>
                )}
                <Field id="co-address" label="Delivery address" error={errors.address} hint="House number, street, suburb and any landmarks.">
                  <textarea
                    id="co-address"
                    autoComplete="street-address"
                    rows={3}
                    className={cn(inputClass(errors.address), 'h-auto py-3')}
                    value={draft.address}
                    onChange={(e) => set('address', e.target.value)}
                    aria-invalid={!!errors.address}
                    aria-describedby={errors.address ? 'co-address-error' : 'co-address-hint'}
                  />
                </Field>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field id="co-city" label="City / town" optional error={errors.city}>
                    <input id="co-city" autoComplete="address-level2" className={inputClass(errors.city)} value={draft.city} onChange={(e) => set('city', e.target.value)} />
                  </Field>
                  <Field id="co-preferred_delivery_time" label="Preferred delivery time" optional>
                    <select
                      id="co-preferred_delivery_time"
                      className={inputClass()}
                      value={draft.preferred_delivery_time}
                      onChange={(e) => set('preferred_delivery_time', e.target.value)}
                    >
                      <option value="">Any time</option>
                      <option value="Morning (8am–12pm)">Morning (8am–12pm)</option>
                      <option value="Afternoon (12pm–5pm)">Afternoon (12pm–5pm)</option>
                      <option value="Weekend">Weekend</option>
                    </select>
                  </Field>
                </div>
              </div>
            ) : (
              <div id="co-pickup_location_id" tabIndex={-1} className="space-y-2 outline-none" role="radiogroup" aria-label="Collection point">
                {pickups.map((p) => (
                  <RadioCard
                    key={p.id}
                    name="pickup"
                    checked={draft.pickup_location_id === p.id}
                    onChange={() => set('pickup_location_id', p.id)}
                    title={p.name}
                    detail={[p.address, p.opening_hours].filter(Boolean).join('\n')}
                    aside="Free"
                  />
                ))}
                {errors.pickup_location_id && (
                  <p className="text-xs font-medium text-danger" role="alert">
                    {errors.pickup_location_id}
                  </p>
                )}
              </div>
            )}
            <Field id="co-notes" label="Order notes" optional>
              <textarea id="co-notes" rows={2} className={cn(inputClass(), 'h-auto py-3')} value={draft.notes} onChange={(e) => set('notes', e.target.value)} />
            </Field>
          </fieldset>

          <fieldset className="space-y-3">
            <legend className="text-lg font-bold">3. Payment</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Payment method">
              {(options?.payment_methods || [{ key: 'ecocash', name: 'EcoCash' }]).map((m) => (
                <button
                  key={m.key}
                  type="button"
                  role="radio"
                  aria-checked={draft.payment_method === m.key}
                  onClick={() => set('payment_method', m.key)}
                  className={cn(
                    'flex h-14 items-center justify-center rounded-xl border bg-white px-3',
                    draft.payment_method === m.key ? 'border-brand-500 ring-2 ring-brand-500' : 'border-line hover:border-brand-300',
                  )}
                  aria-label={m.name}
                >
                  <PaymentLogo method={m.key} className="h-6" />
                </button>
              ))}
            </div>
            <p className="text-sm text-ink-muted">
              After you place the order you’ll get {/^[aeiou]/i.test(methodName) ? 'an' : 'a'} {methodName} prompt on{' '}
              <strong>{differentPayPhone ? draft.pay_phone || 'the number below' : draft.phone || 'your phone'}</strong>. Approve it with your PIN.
            </p>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4 accent-brand-600" checked={differentPayPhone} onChange={(e) => setDifferentPayPhone(e.target.checked)} />
              Pay from a different number
            </label>
            {differentPayPhone && (
              <Field id="co-pay_phone" label={`${methodName} number`} error={errors.pay_phone}>
                <input
                  id="co-pay_phone"
                  type="tel"
                  inputMode="tel"
                  className={inputClass(errors.pay_phone)}
                  value={draft.pay_phone}
                  onChange={(e) => set('pay_phone', e.target.value)}
                  aria-invalid={!!errors.pay_phone}
                />
              </Field>
            )}
          </fieldset>
        </div>

        <aside className="h-fit space-y-4 rounded-2xl bg-surface p-5 lg:sticky lg:top-24" aria-label="Order summary">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold">Order summary</h2>
            <Link href="/shop/cart" className="text-sm font-semibold text-brand-700 hover:underline">
              Edit
            </Link>
          </div>
          <ul className="space-y-3">
            {cart.items.map((l) => (
              <li key={l.id} className="flex gap-3 text-sm">
                <span className="grid h-6 min-w-6 place-items-center rounded-full bg-white px-1 text-xs font-semibold">{l.quantity}</span>
                <span className="min-w-0 flex-1">
                  <span className="line-clamp-2">{l.name}</span>
                  {l.variant_name && <span className="block text-xs text-ink-muted">{l.variant_name}</span>}
                  {l.issue && <span className="block text-xs font-medium text-danger">{l.issue}</span>}
                </span>
                <span className="tabular-nums">{formatMoney(l.line_total, cart.currency)}</span>
              </li>
            ))}
          </ul>
          <div className="border-t border-line pt-3">
            <CouponForm />
          </div>
          <dl className="space-y-2 border-t border-line pt-3 text-sm">
            <div className="flex justify-between">
              <dt className="text-ink-muted">Subtotal</dt>
              <dd className="tabular-nums">{formatMoney(quote?.subtotal ?? cart.subtotal, cart.currency)}</dd>
            </div>
            {Number(quote?.discount ?? cart.discount) > 0 && (
              <div className="flex justify-between text-success">
                <dt>Discount</dt>
                <dd className="tabular-nums">−{formatMoney(quote?.discount ?? cart.discount, cart.currency)}</dd>
              </div>
            )}
            <div className="flex justify-between">
              <dt className="text-ink-muted">
                {draft.delivery_method === 'collection' ? 'Collection' : `Delivery${selectedZone ? ` (${selectedZone.name})` : ''}`}
              </dt>
              <dd className="tabular-nums">{draft.delivery_method === 'collection' ? 'Free' : deliveryLabel}</dd>
            </div>
            <div className="flex justify-between border-t border-line pt-2 text-base font-bold">
              <dt>Total</dt>
              <dd className="tabular-nums">{formatMoney(total, cart.currency)}</dd>
            </div>
          </dl>
          <Button type="submit" size="lg" block disabled={submitting || !cart.can_checkout} aria-busy={submitting}>
            <Icon name="lock" className="h-4 w-4" />
            {submitting ? 'Placing order…' : `Place order · ${formatMoney(total, cart.currency)}`}
          </Button>
          {!cart.can_checkout && <p className="text-center text-xs text-danger">Some items need attention in your cart.</p>}
          <p className="text-center text-xs text-ink-muted">
            By placing your order you agree to our terms. You won’t be charged until you approve the prompt on your phone.
          </p>
          {wa && (
            <ButtonLink href={wa} variant="whatsapp" block size="sm">
              <WhatsAppIcon className="h-4 w-4" /> Prefer to order on WhatsApp?
            </ButtonLink>
          )}
        </aside>
      </form>
    </div>
  );
}
