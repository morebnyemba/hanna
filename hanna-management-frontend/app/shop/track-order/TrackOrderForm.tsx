'use client';

import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';
import { shopApi, toApiError } from '../_lib/client';
import { orderTokenKey, whatsappLink } from '../_lib/format';
import { Button, ButtonLink } from '../_ui/Button';
import { WhatsAppIcon } from '../_ui/Icon';

export function TrackOrderForm() {
  const router = useRouter();
  const [orderNumber, setOrderNumber] = useState('');
  const [contact, setContact] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const help = whatsappLink('Hi Hanna, I need help finding my order.');

  async function onSubmit(ev: FormEvent) {
    ev.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const { order_number, order_token } = await shopApi.orderLookup(orderNumber.trim(), contact.trim());
      sessionStorage.setItem(orderTokenKey(order_number), order_token);
      router.push(`/shop/order/${encodeURIComponent(order_number)}`);
    } catch (err) {
      setError(toApiError(err, 'We couldn’t find that order.').message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate>
      <label className="block text-sm font-medium">
        Order number
        <input
          className="mt-1 block h-12 w-full rounded-xl border border-line px-3 text-base uppercase"
          placeholder="WA-1A2B3C4D"
          autoCapitalize="characters"
          autoComplete="off"
          value={orderNumber}
          onChange={(e) => setOrderNumber(e.target.value)}
          required
        />
      </label>
      <label className="block text-sm font-medium">
        Phone or email
        <input
          className="mt-1 block h-12 w-full rounded-xl border border-line px-3 text-base"
          placeholder="077 123 4567"
          autoComplete="tel"
          value={contact}
          onChange={(e) => setContact(e.target.value)}
          required
        />
      </label>
      {error && (
        <p className="text-sm font-medium text-danger" role="alert">
          {error}
        </p>
      )}
      <Button type="submit" size="lg" block disabled={busy || !orderNumber.trim() || !contact.trim()}>
        {busy ? 'Finding your order…' : 'Find my order'}
      </Button>
      {help && (
        <ButtonLink href={help} variant="ghost" block>
          <WhatsAppIcon className="h-4 w-4" /> Ask us on WhatsApp
        </ButtonLink>
      )}
    </form>
  );
}
