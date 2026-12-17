import Image from 'next/image';
import { cn } from '@/lib/utils';

/**
 * Acceptance marks for the wallets we take through Paynow. Files live in
 * public/shop/payments (sources in CREDITS.md). Card logos are deliberately
 * absent: the integration only accepts mobile wallets.
 */
/** `mark`: the file is an icon (not a wordmark), so the name is set beside it. */
const LOGOS: Record<string, { name: string; src?: string; width: number; height: number; mark?: boolean }> = {
  ecocash: { name: 'EcoCash', src: '/shop/payments/ecocash.png', width: 108, height: 21 },
  telecash: { name: 'Telecash', src: '/shop/payments/telecash.png', width: 100, height: 22 },
  omari: { name: "O'mari", src: '/shop/payments/omari.png', width: 360, height: 109 },
  innbucks: { name: 'InnBucks', src: '/shop/payments/innbucks.png', width: 96, height: 96, mark: true },
};

export const PAYMENT_METHOD_KEYS = ['ecocash', 'innbucks', 'omari', 'telecash'] as const;

export function paymentMethodName(key: string): string {
  return LOGOS[key]?.name || key;
}

export function PaymentLogo({ method, className }: { method: string; className?: string }) {
  const logo = LOGOS[method];
  if (!logo) return <span className={cn('text-sm font-semibold', className)}>{method}</span>;
  if (!logo.src) {
    return <span className={cn('text-sm font-extrabold tracking-tight text-ink', className)}>{logo.name}</span>;
  }
  if (logo.mark) {
    return (
      <span className={cn('inline-flex h-5 items-center gap-1.5', className)}>
        <Image src={logo.src} alt="" width={logo.width} height={logo.height} unoptimized className="h-full w-auto" />
        <span className="text-sm font-extrabold tracking-tight text-ink">{logo.name}</span>
      </span>
    );
  }
  return (
    <Image
      src={logo.src}
      alt={logo.name}
      width={logo.width}
      height={logo.height}
      unoptimized
      className={cn('h-5 w-auto object-contain', className)}
    />
  );
}

/** Row of acceptance marks, e.g. in the footer, cart and checkout. */
export function PaymentLogos({ className, label = 'Payment methods we accept' }: { className?: string; label?: string }) {
  return (
    <ul className={cn('flex flex-wrap items-center gap-2', className)} aria-label={label}>
      {PAYMENT_METHOD_KEYS.map((k) => (
        <li key={k} className="flex h-9 items-center rounded-lg border border-line bg-white px-2.5">
          <PaymentLogo method={k} />
        </li>
      ))}
    </ul>
  );
}
