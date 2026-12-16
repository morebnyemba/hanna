'use client';

/**
 * Ecommerce events for GA4 (gtag) and the Meta Pixel (fbq). Both are only
 * loaded when NEXT_PUBLIC_GA_ID / NEXT_PUBLIC_META_PIXEL_ID are set; without
 * them every call here is a no-op. Purchase uses the same event id as the
 * server-side Conversions API so Meta counts it once.
 */
type Item = {
  id: number | string;
  name: string;
  price?: string | number | null;
  quantity?: number;
  brand?: string;
  category?: string | null;
  variant?: string | null;
};

type Gtag = (...args: unknown[]) => void;
type Fbq = (...args: unknown[]) => void;

declare global {
  interface Window {
    gtag?: Gtag;
    fbq?: Fbq;
  }
}

const num = (v: string | number | null | undefined) => (v === null || v === undefined || v === '' ? 0 : Number(v));

function ga(event: string, params: Record<string, unknown>) {
  if (typeof window !== 'undefined' && window.gtag) window.gtag('event', event, params);
}

function pixel(event: string, params: Record<string, unknown>, eventId?: string) {
  if (typeof window !== 'undefined' && window.fbq) {
    if (eventId) window.fbq('track', event, params, { eventID: eventId });
    else window.fbq('track', event, params);
  }
}

const gaItems = (items: Item[]) =>
  items.map((i) => ({
    item_id: String(i.id),
    item_name: i.name,
    price: num(i.price),
    quantity: i.quantity ?? 1,
    item_brand: i.brand || undefined,
    item_category: i.category || undefined,
    item_variant: i.variant || undefined,
  }));

const value = (items: Item[]) => items.reduce((sum, i) => sum + num(i.price) * (i.quantity ?? 1), 0);

export const track = {
  viewItemList(listName: string, items: Item[]) {
    ga('view_item_list', { item_list_name: listName, items: gaItems(items.slice(0, 24)) });
  },
  viewItem(item: Item, currency = 'USD') {
    ga('view_item', { currency, value: num(item.price), items: gaItems([item]) });
    pixel('ViewContent', { content_ids: [String(item.id)], content_type: 'product', value: num(item.price), currency });
  },
  search(term: string) {
    ga('search', { search_term: term });
    pixel('Search', { search_string: term });
  },
  addToCart(item: Item, currency = 'USD') {
    ga('add_to_cart', { currency, value: value([item]), items: gaItems([item]) });
    pixel('AddToCart', { content_ids: [String(item.id)], content_type: 'product', value: value([item]), currency });
  },
  removeFromCart(item: Item, currency = 'USD') {
    ga('remove_from_cart', { currency, value: value([item]), items: gaItems([item]) });
  },
  beginCheckout(items: Item[], currency = 'USD') {
    ga('begin_checkout', { currency, value: value(items), items: gaItems(items) });
    pixel('InitiateCheckout', { content_ids: items.map((i) => String(i.id)), num_items: items.length, value: value(items), currency });
  },
  addPaymentInfo(method: string, items: Item[], currency = 'USD') {
    ga('add_payment_info', { currency, value: value(items), payment_type: method, items: gaItems(items) });
    pixel('AddPaymentInfo', { value: value(items), currency });
  },
  purchase(orderNumber: string, total: string | number, items: Item[], currency = 'USD', shipping?: string | number) {
    ga('purchase', { transaction_id: orderNumber, currency, value: num(total), shipping: num(shipping), items: gaItems(items) });
    pixel(
      'Purchase',
      { content_ids: items.map((i) => String(i.id)), content_type: 'product', value: num(total), currency },
      `purchase-${orderNumber}`,
    );
  },
};
