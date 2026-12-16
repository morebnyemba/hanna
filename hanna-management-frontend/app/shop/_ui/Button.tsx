import { cva, type VariantProps } from 'class-variance-authority';
import Link from 'next/link';
import type { AnchorHTMLAttributes, ButtonHTMLAttributes } from 'react';
import { cn } from '@/lib/utils';

export const buttonStyles = cva(
  'inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60 select-none',
  {
    variants: {
      variant: {
        primary: 'bg-brand-600 text-white hover:bg-brand-700 active:bg-brand-800',
        secondary: 'bg-white text-ink border border-line hover:bg-surface',
        ghost: 'text-ink hover:bg-surface',
        whatsapp: 'bg-whatsapp text-white hover:brightness-110',
        danger: 'text-danger hover:bg-red-50',
      },
      size: {
        sm: 'h-9 px-3 text-sm',
        md: 'h-11 px-4 text-sm',
        lg: 'h-12 px-6 text-base',
        icon: 'h-11 w-11',
      },
      block: { true: 'w-full' },
    },
    defaultVariants: { variant: 'primary', size: 'md' },
  },
);

type Variants = VariantProps<typeof buttonStyles>;

export function Button({ className, variant, size, block, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & Variants) {
  return <button className={cn(buttonStyles({ variant, size, block }), className)} {...props} />;
}

export function ButtonLink({
  className,
  variant,
  size,
  block,
  href,
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement> & Variants & { href: string }) {
  const external = /^https?:/.test(href);
  if (external) {
    return <a href={href} className={cn(buttonStyles({ variant, size, block }), className)} target="_blank" rel="noopener noreferrer" {...props} />;
  }
  return <Link href={href} className={cn(buttonStyles({ variant, size, block }), className)} {...props} />;
}
