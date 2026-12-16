import type { Metadata } from 'next';
import { TrackOrderForm } from './TrackOrderForm';

export const metadata: Metadata = {
  title: 'Track your order',
  description: 'Check the status of your Hanna Shop order with your order number and the phone or email you used.',
  alternates: { canonical: '/shop/track-order' },
};

export default function TrackOrderPage() {
  return (
    <div className="mx-auto max-w-md px-4 py-12">
      <h1 className="text-2xl font-extrabold">Track your order</h1>
      <p className="mt-2 text-ink-muted">Enter the order number from your confirmation (it starts with WA-) and the phone number or email you used at checkout.</p>
      <TrackOrderForm />
    </div>
  );
}
