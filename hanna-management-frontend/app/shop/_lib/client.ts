'use client';

/**
 * Browser-side storefront API (cart, checkout, typeahead, load-more). Calls go
 * straight to the backend with the session cookie, so a guest's cart follows
 * them across pages.
 */
import axios from 'axios';
import type { Cart, CheckoutOptions, ListingResponse, OrderSummary, ProductCardData } from './types';

/**
 * Dedicated client: guest session cookie only. It never sends a staff/portal
 * JWT (an expired one would 401 even on public endpoints) and never redirects
 * to a login page, unlike the shared admin apiClient.
 */
const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || 'https://backend.hanna.co.zw',
  withCredentials: true,
  timeout: 20_000,
  headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
});

export interface ApiError {
  message: string;
  code?: string;
  status?: number;
  fieldErrors: Record<string, string>;
}

export function toApiError(err: unknown, fallback = 'Something went wrong. Please try again.'): ApiError {
  if (axios.isAxiosError(err)) {
    const data = (err.response?.data || {}) as { error?: unknown; message?: unknown; code?: string; field_errors?: Record<string, string> };
    const message = typeof data.error === 'string' ? data.error : typeof data.message === 'string' ? data.message : fallback;
    if (!err.response) {
      return { message: 'You seem to be offline. Check your connection and try again.', fieldErrors: {} };
    }
    return { message, code: data.code, status: err.response.status, fieldErrors: data.field_errors || {} };
  }
  return { message: fallback, fieldErrors: {} };
}

export const shopApi = {
  cart: () => apiClient.get<Cart>('/crm-api/shop/cart/').then((r) => r.data),
  addItem: (productId: number, quantity = 1, variantId?: number | null) =>
    apiClient
      .post<Cart>('/crm-api/shop/cart/items/', { product_id: productId, quantity, variant_id: variantId || undefined })
      .then((r) => r.data),
  updateItem: (itemId: number, quantity: number) =>
    apiClient.patch<Cart>(`/crm-api/shop/cart/items/${itemId}/`, { quantity }).then((r) => r.data),
  removeItem: (itemId: number) => apiClient.delete<Cart>(`/crm-api/shop/cart/items/${itemId}/`).then((r) => r.data),
  applyCoupon: (code: string) => apiClient.post<Cart>('/crm-api/shop/cart/coupon/', { code }).then((r) => r.data),
  removeCoupon: () => apiClient.delete<Cart>('/crm-api/shop/cart/coupon/').then((r) => r.data),
  suggest: (q: string, signal?: AbortSignal) =>
    apiClient
      .get<{ products: ProductCardData[]; categories: { slug: string; name: string; section: string | null }[] }>(
        '/crm-api/shop/suggest/',
        { params: { q }, signal },
      )
      .then((r) => r.data),
  listing: (query: string) => apiClient.get<ListingResponse>(`/crm-api/shop/products/?${query}`).then((r) => r.data),
  checkoutOptions: () => apiClient.get<CheckoutOptions>('/crm-api/shop/checkout/options/').then((r) => r.data),
  quote: (body: { delivery_method: string; delivery_zone_id?: number | null }) =>
    apiClient
      .post<{ subtotal: string; discount: string; delivery_fee: string; total: string; currency: string; delivery_priced: boolean }>(
        '/crm-api/shop/checkout/quote/',
        body,
      )
      .then((r) => r.data),
  checkout: (body: Record<string, unknown>, idempotencyKey: string) =>
    apiClient
      .post<{ order_number: string; order_token: string; amount: string; currency: string; order: OrderSummary; created: boolean }>(
        '/crm-api/shop/checkout/',
        body,
        { headers: { 'Idempotency-Key': idempotencyKey } },
      )
      .then((r) => r.data),
  order: (orderNumber: string, token: string) =>
    apiClient
      .get<OrderSummary>(`/crm-api/shop/orders/${encodeURIComponent(orderNumber)}/`, { params: { token } })
      .then((r) => r.data),
  pay: (orderNumber: string, body: { token: string; method: string; phone?: string; email?: string }) =>
    apiClient
      .post<{
        success: boolean;
        payment_reference: string;
        instructions?: string;
        paynow_reference?: string;
        requires_otp?: boolean;
        authorization_code?: string;
        deeplink?: string;
        otp_message?: string;
        message?: string;
      }>(`/crm-api/shop/orders/${encodeURIComponent(orderNumber)}/pay/`, body)
      .then((r) => r.data),
  orderLookup: (orderNumber: string, contact: string) =>
    apiClient
      .post<{ order_number: string; order_token: string }>('/crm-api/shop/orders/lookup/', { order_number: orderNumber, contact })
      .then((r) => r.data),
  submitOtp: (paymentReference: string, otp: string) =>
    apiClient
      .post<{ success: boolean; message?: string }>('/crm-api/paynow/submit-otp/', { payment_reference: paymentReference, otp_code: otp })
      .then((r) => r.data),
  paymentStatus: (reference: string) =>
    apiClient
      .get<{ status: 'pending' | 'paid' | 'failed'; message: string }>(`/crm-api/paynow/payment-status/${encodeURIComponent(reference)}/`)
      .then((r) => r.data),
  notifyStock: (productId: number, contact: { email?: string; phone?: string }) =>
    apiClient.post('/crm-api/products/notify-stock/', { product_id: productId, email: contact.email || null, phone: contact.phone || null }),
  review: (body: { product: number; reviewer_name: string; reviewer_email?: string | null; rating: number; comment: string }) =>
    apiClient.post('/crm-api/products/reviews/', body),
};
