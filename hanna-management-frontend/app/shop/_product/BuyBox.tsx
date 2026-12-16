'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { cn } from '@/lib/utils';
import { shopApi, toApiError } from '../_lib/client';
import { formatMoney, productHref, SITE_URL, whatsappLink } from '../_lib/format';
import { useCart } from '../_lib/stores';
import type { ProductDetail, StockStatus } from '../_lib/types';
import { Button, ButtonLink } from '../_ui/Button';
import { Icon, WhatsAppIcon } from '../_ui/Icon';
import { Price } from '../_ui/Price';
import { StockBadge } from '../_ui/StockBadge';
import { QuantityStepper } from '../_shell/CartLines';

function NotifyMe({ productId }: { productId: number }) {
  const [contact, setContact] = useState('');
  const [state, setState] = useState<'idle' | 'busy' | 'done'>('idle');
  const [error, setError] = useState<string | null>(null);
  if (state === 'done') {
    return <p className="rounded-xl bg-green-50 p-3 text-sm font-medium text-success">We’ll let you know as soon as it’s back.</p>;
  }
  return (
    <form
      className="space-y-2"
      onSubmit={async (e) => {
        e.preventDefault();
        const value = contact.trim();
        if (!value) return setError('Enter your phone number or email.');
        setState('busy');
        setError(null);
        try {
          await shopApi.notifyStock(productId, value.includes('@') ? { email: value } : { phone: value });
          setState('done');
        } catch (err) {
          setError(toApiError(err).message);
          setState('idle');
        }
      }}
    >
      <label htmlFor="notify" className="text-sm font-semibold">
        Get notified when it’s back
      </label>
      <div className="flex gap-2">
        <input id="notify" value={contact} onChange={(e) => setContact(e.target.value)} placeholder="Phone or email" className="h-12 min-w-0 flex-1 rounded-xl border border-line px-3 text-[16px] sm:text-sm" />
        <Button type="submit" size="lg" variant="secondary" disabled={state === 'busy'}>
          <Icon name="bell" className="h-4 w-4" /> Notify me
        </Button>
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </form>
  );
}

export function BuyBox({ product }: { product: ProductDetail }) {
  const add = useCart((s) => s.add);
  const variants = product.variants;
  const [variantId, setVariantId] = useState<number | null>(variants.length === 1 ? variants[0].id : null);
  const [qty, setQty] = useState(1);
  const [needVariant, setNeedVariant] = useState(false);
  const variant = variants.find((v) => v.id === variantId) || null;
  const busy = useCart((s) => s.pending.has(`p${product.id}:${variantId || ''}`));
  const boxRef = useRef<HTMLDivElement>(null);
  const [showSticky, setShowSticky] = useState(false);

  const price = variant?.price ?? product.price;
  const status: StockStatus = variant ? variant.stock_status : product.stock_status;
  const left = variant ? variant.stock_left : product.stock_left;
  const maxQty = status === 'low_stock' && left ? left : 20;
  const canBuy = Boolean(price) && status !== 'out_of_stock';

  useEffect(() => {
    const el = boxRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([entry]) => setShowSticky(!entry.isIntersecting && entry.boundingClientRect.top < 0));
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // Group variant options by attribute (e.g. Storage / Colour) when attributes exist.
  const attributeNames = useMemo(() => Array.from(new Set(variants.flatMap((v) => Object.keys(v.attributes || {})))), [variants]);

  const onAdd = async () => {
    if (variants.length && !variant) {
      setNeedVariant(true);
      return;
    }
    await add(product.id, qty, variant?.id ?? null, {
      name: product.name,
      price,
      brand: product.brand,
      category: product.category?.name,
      variantName: variant?.name,
      currency: product.currency,
    });
  };

  const ask = whatsappLink(
    `Hi Hanna, I'm interested in ${product.name}${variant ? ` (${variant.name})` : ''}${product.sku ? ` [${product.sku}]` : ''}. ${SITE_URL}${productHref(product.slug)}`,
  );

  return (
    <div ref={boxRef} className="space-y-5">
      <div className="space-y-2">
        <Price price={price} compareAt={variant ? null : product.compare_at_price} currency={product.currency} size="lg" />
        <StockBadge status={status} left={left} className="text-sm" />
      </div>

      {variants.length > 0 && (
        <fieldset aria-describedby={needVariant ? 'variant-error' : undefined}>
          <legend className="mb-2 text-sm font-semibold">
            {attributeNames.length === 1 ? attributeNames[0][0].toUpperCase() + attributeNames[0].slice(1) : 'Option'}:{' '}
            <span className="font-normal text-ink-muted">{variant ? variant.name : 'Choose one'}</span>
          </legend>
          <div className="flex flex-wrap gap-2">
            {variants.map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => {
                  setVariantId(v.id);
                  setNeedVariant(false);
                  setQty(1);
                }}
                aria-pressed={v.id === variantId}
                className={cn(
                  'min-h-11 rounded-xl border px-4 text-sm font-medium transition',
                  v.id === variantId ? 'border-brand-600 bg-brand-50 text-brand-800 ring-1 ring-brand-600' : 'border-line hover:border-brand-300',
                  v.stock_status === 'out_of_stock' && 'text-ink-subtle line-through decoration-1',
                )}
              >
                {v.name}
                {v.price && v.price !== product.price ? <span className="ml-1 text-xs text-ink-subtle">{formatMoney(v.price, product.currency)}</span> : null}
              </button>
            ))}
          </div>
          {needVariant && (
            <p id="variant-error" className="mt-2 text-sm text-danger" role="alert">
              Choose an option first.
            </p>
          )}
        </fieldset>
      )}

      {canBuy ? (
        <div className="flex gap-3">
          <QuantityStepper value={qty} max={maxQty} onChange={(v) => setQty(Math.max(1, Math.min(maxQty, v)))} label={product.name} />
          <Button size="lg" className="flex-1" onClick={onAdd} disabled={busy}>
            <Icon name="cart" className="h-5 w-5" /> {busy ? 'Adding…' : 'Add to cart'}
          </Button>
        </div>
      ) : price ? (
        <NotifyMe productId={product.id} />
      ) : null}

      {ask && (
        <ButtonLink href={ask} variant="secondary" block size="lg" className="border-green-200 text-whatsapp hover:bg-green-50">
          <WhatsAppIcon /> {price ? 'Ask a question on WhatsApp' : 'Ask for a price on WhatsApp'}
        </ButtonLink>
      )}

      {canBuy && showSticky && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-white/95 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur lg:hidden">
          <div className="mx-auto flex max-w-xl items-center gap-3">
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">{product.name}</p>
              <p className="text-sm font-bold">{formatMoney(price, product.currency)}</p>
            </div>
            <Button size="lg" onClick={onAdd} disabled={busy}>
              {busy ? 'Adding…' : 'Add to cart'}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
