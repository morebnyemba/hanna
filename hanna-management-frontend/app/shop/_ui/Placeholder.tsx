import { cn } from '@/lib/utils';
import { sectionMeta } from '../_lib/sections';
import { Icon } from './Icon';

/** Branded stand-in for a missing product photo: department colour + icon, never a grey box. */
export function ProductPlaceholder({ section, name, className }: { section: string | null; name: string; className?: string }) {
  const meta = sectionMeta(section);
  return (
    <span
      className={cn(
        'flex h-full w-full flex-col items-center justify-center gap-2 bg-gradient-to-br p-4 text-center',
        meta ? meta.accent.gradient : 'from-brand-50 via-white to-white',
        className,
      )}
    >
      <span className={cn('grid h-14 w-14 place-items-center rounded-2xl bg-white/80 shadow-sm', meta ? meta.accent.text : 'text-brand-700')}>
        <Icon name={meta?.icon || 'cart'} className="h-7 w-7" />
      </span>
      <span className="line-clamp-2 max-w-[85%] text-xs font-medium text-ink-muted">{name}</span>
    </span>
  );
}
