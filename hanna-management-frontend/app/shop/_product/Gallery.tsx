'use client';

import Image from 'next/image';
import { useState } from 'react';
import { cn } from '@/lib/utils';
import type { ProductImage } from '../_lib/types';
import { ProductPlaceholder } from '../_ui/Placeholder';

export function Gallery({ images, name, section = null }: { images: ProductImage[]; name: string; section?: string | null }) {
  const [index, setIndex] = useState(0);
  if (!images.length) {
    return (
      <div className="aspect-square overflow-hidden rounded-2xl">
        <ProductPlaceholder section={section} name={name} />
      </div>
    );
  }
  const current = images[Math.min(index, images.length - 1)];
  return (
    <div className="flex flex-col gap-3 lg:flex-row-reverse">
      <div className="relative aspect-square flex-1 overflow-hidden rounded-2xl bg-surface">
        <Image src={current.url} alt={current.alt || name} fill priority sizes="(min-width: 1024px) 560px, 100vw" className="object-contain p-4" />
        {images.length > 1 && (
          <p className="absolute bottom-3 right-3 rounded-full bg-white/90 px-2.5 py-1 text-xs font-semibold" aria-live="polite">
            {index + 1} / {images.length}
          </p>
        )}
      </div>
      {images.length > 1 && (
        <ul className="shop-scroll-x flex gap-2 overflow-x-auto lg:max-h-[560px] lg:flex-col lg:overflow-y-auto" aria-label="Product images">
          {images.map((img, i) => (
            <li key={img.url} className="shrink-0">
              <button
                type="button"
                onClick={() => setIndex(i)}
                className={cn('relative block h-16 w-16 overflow-hidden rounded-xl border-2 bg-surface sm:h-20 sm:w-20', i === index ? 'border-brand-600' : 'border-transparent hover:border-line')}
                aria-label={`Show image ${i + 1} of ${images.length}`}
                aria-current={i === index}
              >
                <Image src={img.url} alt="" fill sizes="80px" className="object-contain p-1" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
