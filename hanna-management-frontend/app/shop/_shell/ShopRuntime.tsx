'use client';

import Script from 'next/script';
import { usePathname, useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useRef } from 'react';
import { useCart } from '../_lib/stores';
import { CartDrawer } from './CartDrawer';
import { Toaster } from './Toaster';

const GA_ID = process.env.NEXT_PUBLIC_GA_ID;
const PIXEL_ID = process.env.NEXT_PUBLIC_META_PIXEL_ID;

function PageViews() {
  const pathname = usePathname();
  const search = useSearchParams();
  const first = useRef(true);
  useEffect(() => {
    // The tags record the first page view themselves; record client-side navigations.
    if (first.current) {
      first.current = false;
      return;
    }
    const params = new URLSearchParams(search.toString());
    params.delete('t'); // order access tokens never go to analytics
    const url = pathname + (params.size ? `?${params}` : '');
    window.gtag?.('event', 'page_view', { page_location: window.location.origin + url });
    window.fbq?.('track', 'PageView');
  }, [pathname, search]);
  return null;
}

/** Client-only pieces of the storefront: cart bootstrap, drawer, toasts and tags. */
export function ShopRuntime() {
  const load = useCart((s) => s.load);
  useEffect(() => {
    load();
  }, [load]);

  return (
    <>
      <CartDrawer />
      <Toaster />
      {GA_ID && (
        <>
          <Script src={`https://www.googletagmanager.com/gtag/js?id=${GA_ID}`} strategy="afterInteractive" />
          <Script id="ga-init" strategy="afterInteractive">
            {`window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}window.gtag=gtag;gtag('js',new Date());gtag('config','${GA_ID}');`}
          </Script>
        </>
      )}
      {PIXEL_ID && (
        <Script id="meta-pixel" strategy="afterInteractive">
          {`!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');fbq('init','${PIXEL_ID}');fbq('track','PageView');`}
        </Script>
      )}
      {(GA_ID || PIXEL_ID) && (
        <Suspense fallback={null}>
          <PageViews />
        </Suspense>
      )}
    </>
  );
}
