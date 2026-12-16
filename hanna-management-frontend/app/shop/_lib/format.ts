const formatters = new Map<string, Intl.NumberFormat>();

/** "$1,250.00" style price. Null/empty → "Ask for price". */
export function formatMoney(amount: string | number | null | undefined, currency = 'USD'): string {
  if (amount === null || amount === undefined || amount === '') return 'Ask for price';
  const value = typeof amount === 'number' ? amount : Number(amount);
  if (!Number.isFinite(value)) return 'Ask for price';
  let f = formatters.get(currency);
  if (!f) {
    f = new Intl.NumberFormat('en-ZW', { style: 'currency', currency, currencyDisplay: 'narrowSymbol', minimumFractionDigits: 2 });
    formatters.set(currency, f);
  }
  return f.format(value);
}

export function productHref(slug: string): string {
  return `/shop/p/${slug}`;
}

/** Parse the numeric id from a "123-product-name" slug. */
export function idFromSlug(slug: string): number | null {
  const m = /^(\d+)(?:-|$)/.exec(slug);
  return m ? Number(m[1]) : null;
}

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || 'https://hanna.co.zw').replace(/\/$/, '');
export const SHOP_NAME = 'Hanna Shop';
export const WHATSAPP_NUMBER = (process.env.NEXT_PUBLIC_WHATSAPP_NUMBER || '').replace(/\D/g, '');

export function whatsappLink(text: string): string | null {
  if (!WHATSAPP_NUMBER) return null;
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(text)}`;
}

/** sessionStorage key: checkout hands the first payment attempt to the order page. */
export const PAY_RESULT_KEY = 'hanna_pay_result_v1';

/** sessionStorage key holding an order's access token once it is stripped from the URL. */
export const orderTokenKey = (orderNumber: string) => `hanna_order_token:${orderNumber}`;
