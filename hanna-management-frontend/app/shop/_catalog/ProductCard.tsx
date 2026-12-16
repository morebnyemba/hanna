import Image from 'next/image';
import Link from 'next/link';
import { productHref } from '../_lib/format';
import type { ProductCardData } from '../_lib/types';
import { ProductPlaceholder } from '../_ui/Placeholder';
import { Price } from '../_ui/Price';
import { Stars } from '../_ui/Stars';
import { StockBadge } from '../_ui/StockBadge';
import { AddToCartButton } from './AddToCartButton';

export function ProductCard({ product, priority = false }: { product: ProductCardData; priority?: boolean }) {
  const href = productHref(product.slug);
  return (
    <article className="group relative flex h-full flex-col overflow-hidden rounded-2xl border border-line bg-white transition-shadow hover:shadow-md">
      <Link href={href} className="relative block aspect-square bg-surface" tabIndex={-1} aria-hidden>
        {product.image ? (
          <Image
            src={product.image.url}
            alt=""
            fill
            sizes="(min-width: 1280px) 280px, (min-width: 768px) 30vw, 50vw"
            className="object-contain p-3 transition-transform duration-300 group-hover:scale-[1.03]"
            priority={priority}
          />
        ) : (
          <ProductPlaceholder section={product.section} name={product.name} />
        )}
        <span className="absolute left-2 top-2 flex flex-col items-start gap-1">
          {product.discount_percent ? (
            <span className="rounded-md bg-sale px-2 py-0.5 text-xs font-bold text-white">−{product.discount_percent}%</span>
          ) : null}
          {product.tags.slice(0, 1).map((t) => (
            <span key={t.slug} className="rounded-md bg-ink/80 px-2 py-0.5 text-xs font-semibold text-white">
              {t.name}
            </span>
          ))}
        </span>
      </Link>
      <div className="flex flex-1 flex-col gap-1.5 p-3">
        {product.brand && <p className="text-xs font-semibold uppercase tracking-wide text-ink-subtle">{product.brand}</p>}
        <h3 className="line-clamp-2 text-sm font-semibold leading-snug">
          <Link href={href} className="after:absolute after:inset-0 after:content-[''] hover:text-brand-700 focus-visible:outline-none">
            {product.name}
          </Link>
        </h3>
        {product.rating ? <Stars rating={product.rating} count={product.review_count} /> : null}
        <Price price={product.price} compareAt={product.compare_at_price} currency={product.currency} size="sm" className="mt-auto pt-1" />
        <StockBadge status={product.stock_status} left={product.stock_left} />
        <div className="relative z-10 pt-1">
          <AddToCartButton product={product} />
        </div>
      </div>
    </article>
  );
}

export function ProductGrid({ products, priorityCount = 0 }: { products: ProductCardData[]; priorityCount?: number }) {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 xl:grid-cols-4">
      {products.map((p, i) => (
        <li key={p.id}>
          <ProductCard product={p} priority={i < priorityCount} />
        </li>
      ))}
    </ul>
  );
}

export function ProductRail({ title, href, products }: { title: string; href?: string; products: ProductCardData[] }) {
  if (!products.length) return null;
  return (
    <section className="py-6" aria-labelledby={`rail-${title}`}>
      <div className="mb-3 flex items-end justify-between gap-4">
        <h2 id={`rail-${title}`} className="text-xl font-bold">
          {title}
        </h2>
        {href && (
          <Link href={href} className="shrink-0 text-sm font-semibold text-brand-700 hover:underline">
            See all
          </Link>
        )}
      </div>
      <ul className="shop-scroll-x -mx-4 flex gap-3 overflow-x-auto px-4 pb-2 sm:gap-4 lg:mx-0 lg:grid lg:grid-cols-4 lg:overflow-visible lg:px-0">
        {products.slice(0, 8).map((p) => (
          <li key={p.id} className="w-[46%] shrink-0 snap-start sm:w-[30%] lg:w-auto">
            <ProductCard product={p} />
          </li>
        ))}
      </ul>
    </section>
  );
}
