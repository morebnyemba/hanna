'use client';

import { create } from 'zustand';
import { track } from './analytics';
import { shopApi, toApiError } from './client';
import type { Cart, CartLine } from './types';

// --- Toasts -------------------------------------------------------------------
export interface Toast {
  id: number;
  message: string;
  tone: 'success' | 'error' | 'info';
  action?: { label: string; href: string };
}

interface ToastState {
  toasts: Toast[];
  push: (message: string, tone?: Toast['tone'], action?: Toast['action']) => void;
  dismiss: (id: number) => void;
}

let toastSeq = 0;
export const useToasts = create<ToastState>((set, get) => ({
  toasts: [],
  push: (message, tone = 'success', action) => {
    const id = ++toastSeq;
    set({ toasts: [...get().toasts.slice(-2), { id, message, tone, action }] });
    setTimeout(() => get().dismiss(id), tone === 'error' ? 6000 : 3500);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

// --- Cart ---------------------------------------------------------------------
export interface AddMeta {
  name: string;
  price?: string | null;
  brand?: string;
  category?: string | null;
  variantName?: string | null;
  currency?: string;
}

interface CartState {
  cart: Cart | null;
  loaded: boolean;
  open: boolean;
  /** item ids / product ids currently being written */
  pending: Set<string>;
  load: () => Promise<void>;
  setOpen: (open: boolean) => void;
  add: (productId: number, quantity: number, variantId: number | null, meta: AddMeta) => Promise<boolean>;
  setQuantity: (line: CartLine, quantity: number) => Promise<void>;
  remove: (line: CartLine) => Promise<void>;
  applyCoupon: (code: string) => Promise<string | null>;
  removeCoupon: () => Promise<void>;
}

const withPending = (s: Set<string>, key: string, on: boolean) => {
  const next = new Set(s);
  if (on) next.add(key);
  else next.delete(key);
  return next;
};

/** Recompute totals locally for an optimistic update (server response replaces it). */
function optimistic(cart: Cart, lineId: number, quantity: number): Cart {
  const items = cart.items
    .map((l) => (l.id === lineId ? { ...l, quantity, line_total: (Number(l.unit_price) * quantity).toFixed(2) } : l))
    .filter((l) => l.quantity > 0);
  const subtotal = items.reduce((s, l) => s + Number(l.line_total), 0);
  return {
    ...cart,
    items,
    item_count: items.reduce((s, l) => s + l.quantity, 0),
    subtotal: subtotal.toFixed(2),
    total: Math.max(0, subtotal - Number(cart.discount)).toFixed(2),
  };
}

export const useCart = create<CartState>((set, get) => ({
  cart: null,
  loaded: false,
  open: false,
  pending: new Set(),

  load: async () => {
    try {
      const cart = await shopApi.cart();
      set({ cart, loaded: true });
    } catch {
      set({ loaded: true });
    }
  },

  setOpen: (open) => set({ open }),

  add: async (productId, quantity, variantId, meta) => {
    const key = `p${productId}:${variantId || ''}`;
    const previous = get().cart;
    set({ pending: withPending(get().pending, key, true) });
    if (previous) set({ cart: { ...previous, item_count: previous.item_count + quantity } });
    try {
      const cart = await shopApi.addItem(productId, quantity, variantId);
      set({ cart, open: true });
      track.addToCart(
        { id: productId, name: meta.name, price: meta.price, quantity, brand: meta.brand, category: meta.category, variant: meta.variantName },
        meta.currency,
      );
      return true;
    } catch (err) {
      set({ cart: previous });
      useToasts.getState().push(toApiError(err, 'Could not add to cart.').message, 'error');
      return false;
    } finally {
      set({ pending: withPending(get().pending, key, false) });
    }
  },

  setQuantity: async (line, quantity) => {
    const previous = get().cart;
    if (!previous) return;
    const key = `l${line.id}`;
    set({ cart: optimistic(previous, line.id, quantity), pending: withPending(get().pending, key, true) });
    try {
      const cart = quantity === 0 ? await shopApi.removeItem(line.id) : await shopApi.updateItem(line.id, quantity);
      set({ cart });
      if (quantity < line.quantity) {
        track.removeFromCart({ id: line.product_id, name: line.name, price: line.unit_price, quantity: line.quantity - quantity }, previous.currency);
      }
    } catch (err) {
      set({ cart: previous });
      useToasts.getState().push(toApiError(err, 'Could not update your cart.').message, 'error');
    } finally {
      set({ pending: withPending(get().pending, key, false) });
    }
  },

  remove: async (line) => {
    await get().setQuantity(line, 0);
  },

  applyCoupon: async (code) => {
    try {
      const cart = await shopApi.applyCoupon(code);
      set({ cart });
      useToasts.getState().push(`Code ${code.toUpperCase()} applied`);
      return null;
    } catch (err) {
      return toApiError(err, 'That code is not valid.').message;
    }
  },

  removeCoupon: async () => {
    try {
      set({ cart: await shopApi.removeCoupon() });
    } catch (err) {
      useToasts.getState().push(toApiError(err).message, 'error');
    }
  },
}));
