import { cn } from '@/lib/utils';
import { formatMoney } from '../_lib/format';

export function Price({
  price,
  compareAt,
  currency = 'USD',
  size = 'md',
  className,
}: {
  price: string | null;
  compareAt?: string | null;
  currency?: string;
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}) {
  if (!price) {
    return <span className={cn('font-semibold text-ink-muted', size === 'lg' ? 'text-lg' : 'text-sm', className)}>Ask for price</span>;
  }
  const saving = compareAt ? Number(compareAt) - Number(price) : 0;
  return (
    <span className={cn('flex flex-wrap items-baseline gap-x-2 gap-y-0.5', className)}>
      <span
        className={cn(
          'font-bold tabular-nums',
          compareAt ? 'text-sale' : 'text-ink',
          size === 'lg' ? 'text-3xl' : size === 'md' ? 'text-lg' : 'text-base',
        )}
      >
        {formatMoney(price, currency)}
      </span>
      {compareAt && (
        <>
          <span className={cn('text-ink-subtle line-through tabular-nums', size === 'lg' ? 'text-base' : 'text-sm')}>
            <span className="sr-only">Was </span>
            {formatMoney(compareAt, currency)}
          </span>
          {size === 'lg' && saving > 0 && (
            <span className="rounded-md bg-rose-50 px-2 py-0.5 text-sm font-semibold text-sale">Save {formatMoney(saving, currency)}</span>
          )}
        </>
      )}
    </span>
  );
}
