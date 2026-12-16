import { cn } from '@/lib/utils';

export function Stars({ rating, count, size = 'sm', className }: { rating: number; count?: number; size?: 'sm' | 'md'; className?: string }) {
  const full = Math.round(rating * 2) / 2;
  return (
    <span className={cn('inline-flex items-center gap-1', className)}>
      <span className="flex" aria-hidden>
        {[1, 2, 3, 4, 5].map((i) => (
          <svg key={i} viewBox="0 0 20 20" className={cn(size === 'md' ? 'h-5 w-5' : 'h-3.5 w-3.5', i <= full ? 'text-amber-400' : i - 0.5 === full ? 'text-amber-300' : 'text-slate-200')} fill="currentColor">
            <path d="M10 15.27 16.18 19l-1.64-7.03L20 7.24l-7.19-.61L10 0 7.19 6.63 0 7.24l5.46 4.73L3.82 19z" />
          </svg>
        ))}
      </span>
      <span className="sr-only">{rating} out of 5 stars</span>
      {count !== undefined && <span className="text-xs text-ink-subtle">({count})</span>}
    </span>
  );
}
