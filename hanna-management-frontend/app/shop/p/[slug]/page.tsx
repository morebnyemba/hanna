import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import { cache } from 'react';
import { Breadcrumbs } from '../../_catalog/Breadcrumbs';
import { JsonLd } from '../../_catalog/JsonLd';
import { ProductRail } from '../../_catalog/ProductCard';
import { ProductViewTracker } from '../../_catalog/Trackers';
import { idFromSlug, productHref, SITE_URL } from '../../_lib/format';
import { sectionMeta } from '../../_lib/sections';
import { getProduct } from '../../_lib/server';
import { BuyBox } from '../../_product/BuyBox';
import { Gallery } from '../../_product/Gallery';
import { RecentlyViewed } from '../../_product/RecentlyViewed';
import { Reviews } from '../../_product/Reviews';
import { Icon } from '../../_ui/Icon';

type Props = { params: Promise<{ slug: string }> };

const load = cache(async (slug: string) => {
  const id = idFromSlug(slug);
  if (!id) notFound();
  return getProduct(id);
});

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const product = await load(slug);
  const description = product.summary || `${product.name} available at Hanna Shop with delivery across Zimbabwe.`;
  const price = product.price ? ` – $${product.price}` : '';
  return {
    title: product.name,
    description,
    alternates: { canonical: productHref(product.slug) },
    openGraph: {
      type: 'website',
      title: `${product.name}${price}`,
      description,
      url: productHref(product.slug),
      images: product.images.slice(0, 4).map((img) => ({ url: img.url, alt: img.alt })),
    },
    other: product.price
      ? { 'product:price:amount': product.price, 'product:price:currency': product.currency }
      : undefined,
  };
}

function productJsonLd(p: Awaited<ReturnType<typeof load>>) {
  const url = `${SITE_URL}${productHref(p.slug)}`;
  const availability = p.stock_status === 'out_of_stock' ? 'https://schema.org/OutOfStock' : p.stock_status === 'low_stock' ? 'https://schema.org/LimitedAvailability' : 'https://schema.org/InStock';
  return {
    '@context': 'https://schema.org',
    '@type': 'Product',
    name: p.name,
    description: p.description || p.summary,
    sku: p.sku || undefined,
    image: p.images.map((i) => i.url),
    brand: p.brand ? { '@type': 'Brand', name: p.brand } : undefined,
    category: p.category?.name,
    url,
    ...(p.price
      ? {
          offers: {
            '@type': 'Offer',
            url,
            priceCurrency: p.currency,
            price: p.price,
            availability,
            itemCondition: 'https://schema.org/NewCondition',
            seller: { '@type': 'Organization', name: 'Hanna Shop' },
          },
        }
      : {}),
    ...(p.rating && p.review_count
      ? { aggregateRating: { '@type': 'AggregateRating', ratingValue: p.rating, reviewCount: p.review_count } }
      : {}),
  };
}

export default async function ProductPage({ params }: Props) {
  const { slug } = await params;
  const product = await load(slug);
  if (slug !== product.slug) permanentRedirect(productHref(product.slug));

  const section = sectionMeta(product.section);
  const crumbs: { label: string; href?: string }[] = [];
  if (section) crumbs.push({ label: section.name, href: `/shop/${section.key}` });
  const leaf = product.breadcrumbs[product.breadcrumbs.length - 1];
  if (leaf && section && leaf.slug !== section.key) {
    crumbs.push({ label: leaf.name, href: `/shop/${section.key}?category=${encodeURIComponent(leaf.slug)}` });
  }
  crumbs.push({ label: product.name });

  return (
    <div className="mx-auto max-w-7xl px-4 py-6">
      <Breadcrumbs items={crumbs} />
      <div className="mt-4 grid gap-8 lg:grid-cols-2 lg:gap-12">
        <Gallery images={product.images} name={product.name} section={product.section} />
        <div>
          {product.brand && <p className="text-sm font-semibold uppercase tracking-wide text-ink-subtle">{product.brand}</p>}
          <h1 className="mt-1 text-2xl font-extrabold leading-tight tracking-tight sm:text-3xl">{product.name}</h1>
          {product.summary && <p className="mt-3 text-ink-muted">{product.summary}</p>}
          <div className="mt-6">
            <BuyBox product={product} />
          </div>
          <ul className="mt-6 grid gap-3 rounded-2xl bg-surface p-4 text-sm sm:grid-cols-2">
            <li className="flex gap-3">
              <Icon name="truck" className="h-5 w-5 shrink-0 text-brand-700" />
              <span>
                <strong className="block">Delivery across Zimbabwe</strong>
                <span className="text-ink-muted">Fee and timing shown at checkout</span>
              </span>
            </li>
            <li className="flex gap-3">
              <Icon name="store" className="h-5 w-5 shrink-0 text-brand-700" />
              <span>
                <strong className="block">Free collection</strong>
                <span className="text-ink-muted">Pick up from our store</span>
              </span>
            </li>
            <li className="flex gap-3">
              <Icon name="shield" className="h-5 w-5 shrink-0 text-brand-700" />
              <span>
                <strong className="block">{product.warranty ? product.warranty.label : 'Genuine products'}</strong>
                <span className="text-ink-muted">{product.warranty ? 'Registered with your order' : 'Sourced from authorised suppliers'}</span>
              </span>
            </li>
            {product.section === 'solar' && (
              <li className="flex gap-3">
                <Icon name="wrench" className="h-5 w-5 shrink-0 text-brand-700" />
                <span>
                  <strong className="block">Installation available</strong>
                  <span className="text-ink-muted">
                    Certified installers. <Link href="/shop/solar-calculator" className="font-medium text-brand-700 underline">Size your system</Link>
                  </span>
                </span>
              </li>
            )}
          </ul>
        </div>
      </div>

      <div className="mt-10 grid gap-10 lg:grid-cols-3">
        <div className="lg:col-span-2">
          {product.description && (
            <section aria-labelledby="desc-heading">
              <h2 id="desc-heading" className="text-xl font-bold">
                Description
              </h2>
              <div className="mt-3 whitespace-pre-line text-ink-muted">{product.description}</div>
            </section>
          )}
          <Reviews product={product} />
        </div>
        <aside className="space-y-6">
          {product.specs.length > 0 && (
            <section aria-labelledby="specs-heading" className="rounded-2xl border border-line p-4">
              <h2 id="specs-heading" className="text-base font-bold">
                Specifications
              </h2>
              <dl className="mt-3 divide-y divide-line text-sm">
                {product.specs.map((s) => (
                  <div key={s.label} className="flex justify-between gap-4 py-2">
                    <dt className="text-ink-muted">{s.label}</dt>
                    <dd className="text-right font-medium">{s.value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          {product.warranty && (
            <section aria-labelledby="warranty-heading" className="rounded-2xl border border-line p-4">
              <h2 id="warranty-heading" className="flex items-center gap-2 text-base font-bold">
                <Icon name="shield" className="h-5 w-5 text-brand-700" /> {product.warranty.label}
              </h2>
              {product.warranty.terms ? (
                <p className="mt-2 whitespace-pre-line text-sm text-ink-muted">{product.warranty.terms}</p>
              ) : (
                <p className="mt-2 text-sm text-ink-muted">Your warranty is registered automatically when your order is fulfilled.</p>
              )}
            </section>
          )}
        </aside>
      </div>

      <ProductRail title="Works well with" products={product.compatible} />
      <ProductRail title="You may also like" products={product.related} href={section ? `/shop/${section.key}` : undefined} />
      <RecentlyViewed excludeId={product.id} />

      <JsonLd data={productJsonLd(product)} />
      <ProductViewTracker product={product} />
    </div>
  );
}
