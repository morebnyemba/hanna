'use client';

/**
 * Order confirmation + payment page. Reached from checkout, the WhatsApp
 * receipt link or the track-order form; access is by signed token (?t=).
 * The order's own status (not the gateway's) is polled: it flips to paid
 * from the Paynow IPN or the background poller, whichever lands first.
 */
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { track } from '../../_lib/analytics';
import { shopApi, toApiError } from '../../_lib/client';
import { formatMoney, orderTokenKey, PAY_RESULT_KEY, SITE_URL, whatsappLink } from '../../_lib/format';
import type { OrderSummary } from '../../_lib/types';
import { useStorageValue } from '../../_lib/useClient';
import { Button, ButtonLink } from '../../_ui/Button';
import { PaymentLogo } from '../../_ui/PaymentLogo';
import { Icon, WhatsAppIcon } from '../../_ui/Icon';
import { cn } from '@/lib/utils';

type PayResult = Awaited<ReturnType<typeof shopApi.pay>> & { error?: string };

const TRACKED_KEY = 'hanna_tracked_purchases_v1';
const METHODS = [
  { key: 'ecocash', name: 'EcoCash' },
  { key: 'innbucks', name: 'InnBucks' },
  { key: 'omari', name: "O'mari" },
  { key: 'telecash', name: 'Telecash' },
];

function useCountdown(until: string | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [until]);
  if (!until) return null;
  const ms = new Date(until).getTime() - now;
  if (ms <= 0) return '0:00';
  const m = Math.floor(ms / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  return `${m}:${String(s).padStart(2, '0')}`;
}

function trackPurchaseOnce(order: OrderSummary) {
  try {
    const done: string[] = JSON.parse(localStorage.getItem(TRACKED_KEY) || '[]');
    if (done.includes(order.order_number)) return;
    track.purchase(
      order.order_number,
      order.total,
      order.items.map((i) => ({ id: i.product_id ?? i.sku, name: i.name, price: i.unit_price, quantity: i.quantity })),
      order.currency,
      order.delivery_fee,
    );
    localStorage.setItem(TRACKED_KEY, JSON.stringify([...done.slice(-49), order.order_number]));
  } catch {
    /* storage unavailable: skip */
  }
}

function Steps({ state }: { state: OrderSummary['state'] }) {
  const steps = ['Order placed', 'Paid', 'On its way'];
  const reached = state === 'dispatched' ? 3 : state === 'paid' ? 2 : 1;
  return (
    <ol className="flex items-center gap-2 text-xs font-medium sm:text-sm" aria-label="Order progress">
      {steps.map((label, i) => (
        <li key={label} className="flex flex-1 items-center gap-2" aria-current={i + 1 === reached ? 'step' : undefined}>
          <span
            className={cn(
              'grid h-7 w-7 shrink-0 place-items-center rounded-full border text-xs',
              i < reached ? 'border-brand-600 bg-brand-600 text-white' : 'border-line text-ink-subtle',
            )}
          >
            {i < reached ? <Icon name="check" className="h-4 w-4" /> : i + 1}
          </span>
          <span className={i < reached ? 'text-ink' : 'text-ink-subtle'}>{label}</span>
          {i < steps.length - 1 && <span className={cn('h-px flex-1', i + 1 < reached ? 'bg-brand-600' : 'bg-line')} aria-hidden />}
        </li>
      ))}
    </ol>
  );
}

function useOrderToken(orderNumber: string, fromUrl: string) {
  const stored = useStorageValue('session', orderTokenKey(orderNumber));
  useEffect(() => {
    const key = orderTokenKey(orderNumber);
    if (fromUrl) {
      sessionStorage.setItem(key, fromUrl);
      // Client-side navigations (e.g. from checkout) skip the inline script.
      const url = new URL(window.location.href);
      if (url.searchParams.has('t')) {
        url.searchParams.delete('t');
        window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash);
      }
    }
  }, [orderNumber, fromUrl]);
  return fromUrl || stored || '';
}

export function OrderView({ orderNumber, token: tokenFromUrl }: { orderNumber: string; token: string }) {
  const token = useOrderToken(orderNumber, tokenFromUrl);
  const [copied, setCopied] = useState(false);
  const [order, setOrder] = useState<OrderSummary | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [payResult, setPayResult] = useState<PayResult | null>(null);
  const [payStartedAt, setPayStartedAt] = useState<number | null>(null);
  const [method, setMethod] = useState('ecocash');
  const [phone, setPhone] = useState('');
  const [paying, setPaying] = useState(false);
  const [payError, setPayError] = useState<string | null>(null);
  const [otp, setOtp] = useState('');
  const [otpState, setOtpState] = useState<{ busy: boolean; message: string | null; ok: boolean }>({ busy: false, message: null, ok: false });
  const statusRef = useRef<HTMLDivElement>(null);

  const fetchOrder = useCallback(async () => {
    if (!token) return null;
    try {
      const o = await shopApi.order(orderNumber, token);
      setOrder(o);
      setLoadError(null);
      return o;
    } catch (err) {
      const e = toApiError(err, 'Could not load your order.');
      setLoadError(e.status === 404 ? 'This order link is invalid or has expired.' : e.message);
      return null;
    }
  }, [orderNumber, token]);

  // First load + pick up the payment attempt started at checkout.
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(PAY_RESULT_KEY);
      if (raw) {
        const saved = JSON.parse(raw);
        if (saved.order === orderNumber) {
          setPayResult(saved.result);
          setMethod(saved.method || 'ecocash');
          setPhone(saved.phone || '');
          if (!saved.result?.error) setPayStartedAt(saved.at || Date.now());
          else setPayError(saved.result.error);
        }
      }
    } catch {
      /* ignore */
    }
    void fetchOrder().then((o) => {
      if (o) setPhone((p) => p || o.contact_phone || '');
    });
  }, [fetchOrder, orderNumber]);

  // No token anywhere (opened without ?t= in a new session).
  const [checkedToken, setCheckedToken] = useState(false);
  useEffect(() => {
    const id = setTimeout(() => setCheckedToken(true), 300);
    return () => clearTimeout(id);
  }, []);
  useEffect(() => {
    if (checkedToken && !token && !order) setLoadError('Open this order from your WhatsApp message, or find it with your order number and phone.');
  }, [checkedToken, token, order]);

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(`${SITE_URL}/shop/order/${encodeURIComponent(orderNumber)}?t=${encodeURIComponent(token)}`);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      /* clipboard blocked */
    }
  }

  // Poll while unpaid: fast right after a payment prompt, slower otherwise.
  const state = order?.state;
  useEffect(() => {
    if (!state || state === 'paid' || state === 'dispatched') return;
    const recent = payStartedAt && Date.now() - payStartedAt < 4 * 60_000;
    const id = setInterval(() => void fetchOrder(), recent ? 4000 : 20_000);
    return () => clearInterval(id);
  }, [state, payStartedAt, fetchOrder]);

  useEffect(() => {
    if (order && (order.state === 'paid' || order.state === 'dispatched')) {
      trackPurchaseOnce(order);
      sessionStorage.removeItem(PAY_RESULT_KEY);
      statusRef.current?.focus();
    }
  }, [order]);

  async function startPayment(ev: FormEvent) {
    ev.preventDefault();
    if (paying) return;
    setPaying(true);
    setPayError(null);
    setOtpState({ busy: false, message: null, ok: false });
    try {
      const result = await shopApi.pay(orderNumber, { token, method, phone });
      setPayResult(result);
      setPayStartedAt(Date.now());
      void fetchOrder();
    } catch (err) {
      const e = toApiError(err, 'Could not start the payment. Please try again.');
      setPayError(e.message);
      if (e.code === 'already_paid' || e.code === 'expired') void fetchOrder();
    } finally {
      setPaying(false);
    }
  }

  async function submitOtp(ev: FormEvent) {
    ev.preventDefault();
    if (!payResult?.payment_reference || !otp.trim()) return;
    setOtpState({ busy: true, message: null, ok: false });
    try {
      const r = await shopApi.submitOtp(payResult.payment_reference, otp.trim());
      setOtpState({ busy: false, message: r.message || 'Code accepted. Confirming your payment…', ok: r.success });
      void fetchOrder();
    } catch (err) {
      setOtpState({ busy: false, message: toApiError(err, 'That code was not accepted.').message, ok: false });
    }
  }

  const countdown = useCountdown(order?.state === 'awaiting_payment' ? order.reservation_expires_at : null);

  if (loadError && !order) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <Icon name="info" className="mx-auto h-10 w-10 text-ink-subtle" />
        <h1 className="mt-4 text-2xl font-bold">We couldn’t open this order</h1>
        <p className="mt-2 text-ink-muted">{loadError}</p>
        <ButtonLink href="/shop/track-order" className="mt-6">
          Find my order
        </ButtonLink>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10" aria-busy>
        <div className="h-8 w-64 animate-pulse rounded bg-surface" />
        <div className="mt-6 h-48 animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  const paid = order.state === 'paid' || order.state === 'dispatched';
  const waiting = order.state === 'awaiting_payment' && !!payResult && !payResult.error && !!payStartedAt;
  const help = whatsappLink(`Hi Hanna, I need help with order ${order.order_number}.`);

  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <div ref={statusRef} tabIndex={-1} className="outline-none" aria-live="polite">
        {paid ? (
          <div className="rounded-2xl bg-green-50 p-6 text-center">
            <span className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-success text-white">
              <Icon name="check" className="h-7 w-7" />
            </span>
            <h1 className="mt-3 text-2xl font-extrabold">{order.state === 'dispatched' ? 'Your order is on its way' : 'Payment received. Thank you!'}</h1>
            <p className="mt-1 text-ink-muted">
              Order <strong className="text-ink">{order.order_number}</strong>
              {order.contact_phone ? ` · We’ll keep you posted on WhatsApp at ${order.contact_phone}.` : ''}
            </p>
          </div>
        ) : order.state === 'expired' ? (
          <div className="rounded-2xl bg-amber-50 p-6">
            <h1 className="text-2xl font-extrabold">Your reservation expired</h1>
            <p className="mt-1 text-ink-muted">
              Order <strong className="text-ink">{order.order_number}</strong> wasn’t paid in time, so we released the items. You can still pay below if they’re in stock.
            </p>
          </div>
        ) : (
          <div className="rounded-2xl bg-brand-50 p-6">
            <h1 className="text-2xl font-extrabold">{waiting ? 'Approve the payment on your phone' : 'Complete your payment'}</h1>
            <p className="mt-1 text-ink-muted">
              Order <strong className="text-ink">{order.order_number}</strong> · {formatMoney(order.total, order.currency)}
              {countdown && (
                <>
                  {' '}
                  · items reserved for <strong className="tabular-nums text-ink">{countdown}</strong>
                </>
              )}
            </p>
            {waiting && (
              <div className="mt-4 flex items-start gap-3 rounded-xl bg-white p-4 text-sm">
                <span className="mt-0.5 h-5 w-5 shrink-0 animate-spin rounded-full border-2 border-brand-200 border-t-brand-600" aria-hidden />
                <div className="space-y-2">
                  <p>{payResult?.instructions || 'Check your phone and enter your PIN to approve the payment.'}</p>
                  {payResult?.authorization_code && (
                    <p>
                      InnBucks code: <strong className="font-mono text-base tracking-widest">{payResult.authorization_code}</strong>
                    </p>
                  )}
                  {payResult?.deeplink && (
                    <a href={payResult.deeplink} className="inline-block font-semibold text-brand-700 underline">
                      Open the InnBucks app
                    </a>
                  )}
                  <p className="text-ink-muted">This page updates automatically once the payment is confirmed.</p>
                </div>
              </div>
            )}
            {waiting && payResult?.requires_otp && (
              <form onSubmit={submitOtp} className="mt-3 flex flex-wrap items-end gap-2 rounded-xl bg-white p-4">
                <label className="block flex-1 text-sm font-medium">
                  {payResult.otp_message || 'Enter the code sent to your phone'}
                  <input
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    className="mt-1 block h-12 w-full rounded-xl border border-line px-3 font-mono text-lg tracking-widest"
                    value={otp}
                    onChange={(e) => setOtp(e.target.value)}
                  />
                </label>
                <Button type="submit" disabled={otpState.busy || !otp.trim()}>
                  {otpState.busy ? 'Checking…' : 'Confirm'}
                </Button>
                {otpState.message && <p className={cn('w-full text-sm', otpState.ok ? 'text-success' : 'text-danger')}>{otpState.message}</p>}
              </form>
            )}
          </div>
        )}
      </div>

      {!paid && (
        <form onSubmit={startPayment} className="mt-6 space-y-3 rounded-2xl border border-line p-5">
          <h2 className="text-base font-bold">{waiting ? 'Didn’t get a prompt? Try again or switch wallet' : 'Pay with mobile money'}</h2>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Payment method">
            {METHODS.map((m) => (
              <button
                key={m.key}
                type="button"
                role="radio"
                aria-checked={method === m.key}
                onClick={() => setMethod(m.key)}
                className={cn(
                  'flex h-14 items-center justify-center rounded-xl border bg-white px-3',
                  method === m.key ? 'border-brand-500 ring-2 ring-brand-500' : 'border-line hover:border-brand-300',
                )}
                aria-label={m.name}
              >
                <PaymentLogo method={m.key} className="h-6" />
              </button>
            ))}
          </div>
          <label className="block text-sm font-medium">
            Wallet phone number
            <input
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              className="mt-1 block h-12 w-full rounded-xl border border-line px-3 text-base"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              required
            />
          </label>
          {payError && (
            <p className="text-sm font-medium text-danger" role="alert">
              {payError}
            </p>
          )}
          <Button type="submit" size="lg" block disabled={paying || !phone.trim()}>
            {paying ? 'Sending prompt…' : waiting ? 'Send a new prompt' : `Pay ${formatMoney(order.total, order.currency)}`}
          </Button>
        </form>
      )}

      <p className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-muted">
        <Icon name="lock" className="h-4 w-4" /> This order’s private link lets you come back to it. Keep it to yourself.
        <button type="button" onClick={copyLink} className="font-semibold text-brand-700 underline">
          {copied ? 'Link copied' : 'Copy order link'}
        </button>
      </p>

      <section className="mt-8 rounded-2xl border border-line p-5" aria-labelledby="order-items">
        <Steps state={order.state} />
        <h2 id="order-items" className="mt-6 text-base font-bold">
          Items
        </h2>
        <ul className="mt-2 divide-y divide-line text-sm">
          {order.items.map((i, idx) => (
            <li key={idx} className="flex justify-between gap-4 py-2">
              <span>
                {i.quantity} × {i.name}
              </span>
              <span className="tabular-nums">{formatMoney(i.total, order.currency)}</span>
            </li>
          ))}
        </ul>
        <dl className="mt-3 space-y-1 border-t border-line pt-3 text-sm">
          <div className="flex justify-between">
            <dt className="text-ink-muted">Subtotal</dt>
            <dd className="tabular-nums">{formatMoney(order.subtotal, order.currency)}</dd>
          </div>
          {Number(order.discount) > 0 && (
            <div className="flex justify-between text-success">
              <dt>Discount</dt>
              <dd className="tabular-nums">−{formatMoney(order.discount, order.currency)}</dd>
            </div>
          )}
          <div className="flex justify-between">
            <dt className="text-ink-muted">{order.delivery_method === 'collection' ? 'Collection' : 'Delivery'}</dt>
            <dd className="tabular-nums">
              {order.delivery_method === 'collection'
                ? 'Free'
                : order.delivery_method === 'delivery' && !order.delivery_zone && Number(order.delivery_fee) === 0
                  ? 'To be confirmed'
                  : Number(order.delivery_fee) === 0
                    ? 'Free'
                    : formatMoney(order.delivery_fee, order.currency)}
            </dd>
          </div>
          <div className="flex justify-between pt-1 text-base font-bold">
            <dt>Total</dt>
            <dd className="tabular-nums">{formatMoney(order.total, order.currency)}</dd>
          </div>
        </dl>

        <div className="mt-6 grid gap-4 text-sm sm:grid-cols-2">
          <div>
            <h3 className="font-semibold">{order.delivery_method === 'collection' ? 'Collect from' : 'Deliver to'}</h3>
            {order.delivery_method === 'collection' && order.pickup_location ? (
              <p className="mt-1 whitespace-pre-line text-ink-muted">
                {order.pickup_location.name}
                {'\n'}
                {order.pickup_location.address}
                {order.pickup_location.opening_hours ? `\n${order.pickup_location.opening_hours}` : ''}
              </p>
            ) : (
              <p className="mt-1 whitespace-pre-line text-ink-muted">
                {[order.contact_name, order.delivery_address, order.delivery_city].filter(Boolean).join('\n')}
                {order.delivery_estimate ? `\nEstimated: ${order.delivery_estimate}` : ''}
              </p>
            )}
          </div>
          {(order.dispatch_date || order.tracking_number) && (
            <div>
              <h3 className="font-semibold">Shipping</h3>
              <p className="mt-1 text-ink-muted">
                {order.dispatch_date && <>Dispatched {new Date(order.dispatch_date).toLocaleDateString('en-ZW')}</>}
                {order.tracking_number && <><br />Tracking: {order.tracking_number}</>}
              </p>
            </div>
          )}
        </div>
      </section>

      <div className="mt-6 flex flex-wrap gap-3">
        {help && (
          <ButtonLink href={help} variant="whatsapp">
            <WhatsAppIcon /> Help with this order
          </ButtonLink>
        )}
        <ButtonLink href="/shop" variant="secondary">
          Continue shopping
        </ButtonLink>
      </div>
      <p className="mt-4 text-xs text-ink-muted">
        Lost this page? You can always find it again on{' '}
        <Link href="/shop/track-order" className="underline">
          Track order
        </Link>{' '}
        with your order number and phone.
      </p>
    </div>
  );
}
