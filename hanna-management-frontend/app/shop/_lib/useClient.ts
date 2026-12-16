'use client';

import { useSyncExternalStore } from 'react';

const noopSubscribe = () => () => {};

/** false during SSR and hydration, true afterwards: for browser-only UI without effects. */
export function useIsClient(): boolean {
  return useSyncExternalStore(noopSubscribe, () => true, () => false);
}

/** Raw Web Storage value, hydration-safe (null on the server), updated across tabs. */
export function useStorageValue(kind: 'local' | 'session', key: string): string | null {
  return useSyncExternalStore(
    (onChange) => {
      window.addEventListener('storage', onChange);
      return () => window.removeEventListener('storage', onChange);
    },
    () => {
      try {
        return (kind === 'local' ? localStorage : sessionStorage).getItem(key);
      } catch {
        return null;
      }
    },
    () => null,
  );
}
