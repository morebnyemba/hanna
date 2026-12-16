import type { MetadataRoute } from 'next';
import { SITE_URL } from './shop/_lib/format';

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: '*',
        allow: ['/shop', '/'],
        disallow: [
          '/admin',
          '/client',
          '/manufacturer',
          '/technician',
          '/retailer',
          '/retailer-branch',
          '/login',
          '/portals',
          '/api',
          '/shop/cart',
          '/shop/checkout',
          '/shop/order',
          '/shop/search',
        ],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
