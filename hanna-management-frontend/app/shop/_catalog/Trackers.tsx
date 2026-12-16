'use client';

import { useEffect } from 'react';
import { track } from '../_lib/analytics';
import type { ProductCardData, ProductDetail } from '../_lib/types';

export function ListingTracker({ listName, products, query }: { listName: string; products: ProductCardData[]; query?: string }) {
  const key = products.map((p) => p.id).join(',');
  useEffect(() => {
    track.viewItemList(listName, products.map((p) => ({ id: p.id, name: p.name, price: p.price, brand: p.brand, category: p.category?.name })));
    if (query) track.search(query);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listName, key, query]);
  return null;
}

export const RECENT_KEY = 'hanna_recently_viewed_v2';

export function ProductViewTracker({ product }: { product: ProductDetail }) {
  useEffect(() => {
    track.viewItem({ id: product.id, name: product.name, price: product.price, brand: product.brand, category: product.category?.name }, product.currency);
    try {
      const list: unknown = JSON.parse(localStorage.getItem(RECENT_KEY) || '[]');
      const prev = Array.isArray(list) ? (list as ProductCardData[]) : [];
      // Store the card shape only (keeps localStorage small).
      // eslint-disable-next-line @typescript-eslint/no-unused-vars
      const { description, images, variants, specs, breadcrumbs, warranty, reviews, related, compatible, updated_at, ...card } = product;
      localStorage.setItem(RECENT_KEY, JSON.stringify([card, ...prev.filter((p) => p.id !== product.id)].slice(0, 12)));
    } catch {
      /* storage full or blocked */
    }
  }, [product]);
  return null;
}

export function parseRecentlyViewed(raw: string | null, excludeId?: number): ProductCardData[] {
  try {
    const list: unknown = JSON.parse(raw || '[]');
    return (Array.isArray(list) ? (list as ProductCardData[]) : []).filter((p) => p && p.id !== excludeId).slice(0, 8);
  } catch {
    return [];
  }
}
