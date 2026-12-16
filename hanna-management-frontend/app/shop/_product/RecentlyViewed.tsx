'use client';

import { useMemo } from 'react';
import { ProductRail } from '../_catalog/ProductCard';
import { parseRecentlyViewed, RECENT_KEY } from '../_catalog/Trackers';
import { useStorageValue } from '../_lib/useClient';

export function RecentlyViewed({ excludeId }: { excludeId?: number }) {
  const raw = useStorageValue('local', RECENT_KEY);
  const items = useMemo(() => parseRecentlyViewed(raw, excludeId), [raw, excludeId]);
  return <ProductRail title="Recently viewed" products={items} />;
}
