'use client';

import Link from 'next/link';
import { cn } from '@/lib/utils';
import { useToasts } from '../_lib/stores';
import { Icon } from '../_ui/Icon';

export function Toaster() {
  const toasts = useToasts((s) => s.toasts);
  const dismiss = useToasts((s) => s.dismiss);
  return (
    <div aria-live="polite" role="status" className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4 pb-[env(safe-area-inset-bottom)]">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={cn(
            'pointer-events-auto flex w-full max-w-sm items-center gap-3 rounded-xl px-4 py-3 text-sm font-medium text-white shadow-lg animate-in fade-in slide-in-from-bottom-2',
            t.tone === 'error' ? 'bg-danger' : t.tone === 'info' ? 'bg-ink' : 'bg-slate-900',
          )}
        >
          <Icon name={t.tone === 'error' ? 'info' : 'check'} className="h-5 w-5 shrink-0" />
          <span className="flex-1">{t.message}</span>
          {t.action && (
            <Link href={t.action.href} className="font-semibold underline">
              {t.action.label}
            </Link>
          )}
          <button type="button" onClick={() => dismiss(t.id)} aria-label="Dismiss" className="-mr-1 rounded p-1 hover:bg-white/10">
            <Icon name="close" className="h-4 w-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
