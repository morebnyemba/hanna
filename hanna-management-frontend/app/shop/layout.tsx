import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';
import { SITE_URL } from './_lib/format';
import { getSections } from './_lib/server';
import { ShopFooter } from './_shell/ShopFooter';
import { ShopHeader } from './_shell/ShopHeader';
import { ShopRuntime } from './_shell/ShopRuntime';

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: 'Hanna Shop: Solar, Appliances, Phones & More in Zimbabwe',
    template: '%s | Hanna Shop',
  },
  description:
    'Shop solar kits, home appliances, smartphones, Starlink, tech and furniture online. Delivery across Zimbabwe, warranty on every product, pay with EcoCash or InnBucks.',
  openGraph: {
    type: 'website',
    siteName: 'Hanna Shop',
    locale: 'en_ZW',
  },
  twitter: { card: 'summary_large_image' },
  alternates: { canonical: '/shop' },
};

/** Ops-controlled promo line, e.g. "Free delivery in Harare on orders over $500". */
const ANNOUNCEMENT = process.env.NEXT_PUBLIC_SHOP_ANNOUNCEMENT;

export const viewport: Viewport = {
  themeColor: '#4f46e5',
};

export default async function ShopLayout({ children }: { children: ReactNode }) {
  const sections = await getSections();
  return (
    <div className="shop-root flex min-h-dvh flex-col bg-white">
      <a href="#main" className="sr-only z-50 rounded-lg bg-brand-600 px-4 py-2 text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4">
        Skip to content
      </a>
      {ANNOUNCEMENT && (
        <p className="bg-ink px-4 py-2 text-center text-xs font-semibold text-white sm:text-sm">{ANNOUNCEMENT}</p>
      )}
      <ShopHeader sections={sections} />
      <main id="main" className="flex-1">
        {children}
      </main>
      <ShopFooter />
      <ShopRuntime />
    </div>
  );
}
