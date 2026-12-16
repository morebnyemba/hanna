import { cn } from '@/lib/utils';
import type { StockStatus } from '../_lib/types';

export function StockBadge({ status, left, className }: { status: StockStatus; left?: number | null; className?: string }) {
  const map = {
    in_stock: { dot: 'bg-success', text: 'text-success', label: 'In stock' },
    low_stock: { dot: 'bg-warning', text: 'text-warning', label: left ? `Only ${left} left` : 'Low stock' },
    out_of_stock: { dot: 'bg-ink-subtle', text: 'text-ink-subtle', label: 'Out of stock' },
  }[status];
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs font-semibold', map.text, className)}>
      <span className={cn('h-2 w-2 rounded-full', map.dot)} aria-hidden />
      {map.label}
    </span>
  );
}
