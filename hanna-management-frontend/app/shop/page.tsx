import Image from 'next/image';
import Link from 'next/link';
import { JsonLd } from './_catalog/JsonLd';
import { ProductGrid, ProductRail } from './_catalog/ProductCard';
import { KitCard } from './_home/KitCard';
import { SHOP_NAME, SITE_URL } from './_lib/format';
import { SECTIONS } from './_lib/sections';
import { getHome, getListingSafe, getSections } from './_lib/server';
import type { ProductCardData } from './_lib/types';
import { RecentlyViewed } from './_product/RecentlyViewed';
import { ButtonLink } from './_ui/Button';
import { Icon } from './_ui/Icon';
import { Stars } from './_ui/Stars';
import { cn } from '@/lib/utils';

/** A rail with fewer cards than this looks empty; those products go into one shared grid instead. */
const MIN_RAIL = 4;

const TRUST = [
  { icon: 'truck', title: 'Nationwide delivery', body: 'Or collect free in store' },
  { icon: 'shield', title: 'Warranty on everything', body: 'Genuine, registered products' },
  { icon: 'lock', title: 'Pay from your phone', body: 'EcoCash · InnBucks · O’mari' },
  { icon: 'wrench', title: 'Expert installation', body: 'Solar & Starlink, done right' },
];

export default async function ShopHome() {
  const [summaries, home, deals, ...rails] = await Promise.all([
    getSections(),
    getHome(),
    getListingSafe({ on_sale: true, sort: 'featured', page_size: 8 }),
    ...SECTIONS.map((s) => getListingSafe({ section: s.key, sort: 'featured', in_stock: true, page_size: 8 })),
  ]);
  const counts = new Map(summaries.map((s) => [s.key, s.count]));
  const images = new Map(home.sections.map((s) => [s.key, s.image]));
  const totalProducts = summaries.reduce((n, s) => n + s.count, 0);
  const { reviews } = home;
  const showRating = reviews.average !== null && reviews.count >= 5;

  // Full rails for well-stocked departments; everything else shares one grid.
  const fullRails: { key: string; name: string; products: ProductCardData[] }[] = [];
  const leftovers: ProductCardData[] = [];
  const dealProducts = deals?.results || [];
  const dealsRail = dealProducts.length >= MIN_RAIL;
  if (!dealsRail) leftovers.push(...dealProducts);
  const seen = new Set(dealProducts.map((p) => p.id));
  SECTIONS.forEach((s, i) => {
    const products = (rails[i]?.results || []).filter((p) => !seen.has(p.id));
    products.forEach((p) => seen.add(p.id));
    if (products.length >= MIN_RAIL) fullRails.push({ key: s.key, name: s.name, products });
    else leftovers.push(...products);
  });
  const heroTiles = SECTIONS.filter((s) => (counts.get(s.key) ?? 1) > 0).slice(0, 3);

  return (
    <div>
      {/* Hero */}
      <section className="relative overflow-hidden bg-brand-950 text-white">
        <div aria-hidden className="pointer-events-none absolute -left-32 -top-32 h-96 w-96 rounded-full bg-brand-500/40 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -bottom-40 right-0 h-[28rem] w-[28rem] rounded-full bg-amber-400/20 blur-3xl" />
        <div className="relative mx-auto grid max-w-7xl gap-10 px-4 py-12 sm:py-16 lg:grid-cols-[1.1fr_1fr] lg:items-center">
          <div>
            <p className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold uppercase tracking-wider text-brand-100 ring-1 ring-white/15">
              <Icon name="sparkle" className="h-3.5 w-3.5 text-amber-300" /> Solar · Appliances · Phones · Starlink
            </p>
            <h1 className="mt-5 text-4xl font-black leading-[1.05] tracking-tight sm:text-6xl">
              Power your home.
              <br />
              <span className="bg-gradient-to-r from-amber-300 via-orange-300 to-rose-300 bg-clip-text text-transparent">Upgrade your life.</span>
            </h1>
            <p className="mt-5 max-w-xl text-lg text-brand-100/90">
              Genuine solar systems, appliances and phones with warranty, delivered anywhere in Zimbabwe. Pay in seconds from your phone.
            </p>
            <div className="mt-7 flex flex-wrap gap-3">
              <ButtonLink href="/shop/solar" size="lg" className="bg-amber-400 text-ink hover:bg-amber-300 active:bg-amber-500">
                Shop solar <Icon name="arrowRight" className="h-4 w-4" />
              </ButtonLink>
              <ButtonLink href="/shop/solar-calculator" size="lg" variant="ghost" className="text-white ring-1 ring-white/30 hover:bg-white/10">
                Size my system
              </ButtonLink>
            </div>
            <dl className="mt-8 flex flex-wrap gap-x-8 gap-y-3 text-sm">
              {showRating && (
                <div>
                  <dt className="sr-only">Customer rating</dt>
                  <dd className="flex items-center gap-2">
                    <span className="text-2xl font-extrabold">{reviews.average}</span>
                    <span className="text-brand-100/80">
                      <Stars rating={reviews.average!} /> from {reviews.count} reviews
                    </span>
                  </dd>
                </div>
              )}
              {totalProducts > 0 && (
                <div>
                  <dt className="sr-only">Range</dt>
                  <dd>
                    <span className="text-2xl font-extrabold">{totalProducts}</span> <span className="text-brand-100/80">products to choose from</span>
                  </dd>
                </div>
              )}
            </dl>
          </div>

          <ul className="hidden grid-cols-2 gap-3 sm:grid sm:gap-4" aria-label="Featured departments">
            {heroTiles.map((s, i) => {
              const img = images.get(s.key);
              return (
                <li key={s.key} className={cn(i === 0 && 'row-span-2')}>
                  <Link
                    href={`/shop/${s.key}`}
                    className={cn(
                      'group relative flex h-full min-h-40 flex-col justify-end overflow-hidden rounded-3xl bg-gradient-to-br p-4 text-ink shadow-xl ring-1 ring-white/10 transition hover:-translate-y-1',
                      s.accent.gradient,
                      i === 0 && 'min-h-[21rem]',
                    )}
                  >
                    {img ? (
                      <Image
                        src={img.url}
                        alt=""
                        fill
                        priority={i < 2}
                        sizes="(min-width: 1024px) 280px, 45vw"
                        className="object-contain p-6 pb-16 transition-transform duration-500 group-hover:scale-105"
                      />
                    ) : (
                      <Icon name={s.icon} className={cn('absolute right-4 top-4 opacity-80', s.accent.text, i === 0 ? 'h-24 w-24' : 'h-12 w-12')} />
                    )}
                    <span className="relative">
                      <span className="block text-lg font-extrabold">{s.name}</span>
                      <span className="flex items-center gap-1 text-xs font-semibold text-ink-muted">
                        Shop now <Icon name="arrowRight" className="h-3 w-3 transition-transform group-hover:translate-x-1" />
                      </span>
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      </section>

      {/* Trust */}
      <section aria-label="Why shop with us" className="border-b border-line bg-white">
        <ul className="mx-auto grid max-w-7xl grid-cols-2 gap-4 px-4 py-5 lg:grid-cols-4">
          {TRUST.map((t) => (
            <li key={t.title} className="flex items-start gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-700">
                <Icon name={t.icon} />
              </span>
              <span>
                <strong className="block text-sm">{t.title}</strong>
                <span className="text-xs text-ink-muted sm:text-sm">{t.body}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <div className="mx-auto max-w-7xl px-4">
        {/* Departments */}
        <section className="py-10" aria-labelledby="dept-heading">
          <h2 id="dept-heading" className="text-2xl font-extrabold tracking-tight">
            Shop by department
          </h2>
          <ul className="mt-5 grid grid-cols-3 gap-3 sm:grid-cols-6">
            {SECTIONS.map((s) => {
              const img = images.get(s.key);
              const n = counts.get(s.key);
              return (
                <li key={s.key}>
                  <Link href={`/shop/${s.key}`} className="group flex flex-col items-center gap-2 text-center">
                    <span className={cn('relative grid aspect-square w-full place-items-center overflow-hidden rounded-2xl bg-gradient-to-br transition group-hover:shadow-lg', s.accent.gradient)}>
                      {img ? (
                        <Image src={img.url} alt="" fill sizes="(min-width: 640px) 180px, 30vw" className="object-contain p-3 transition-transform duration-300 group-hover:scale-110" />
                      ) : (
                        <Icon name={s.icon} className={cn('h-10 w-10 transition-transform group-hover:scale-110', s.accent.text)} />
                      )}
                    </span>
                    <span className="text-sm font-bold group-hover:text-brand-700">{s.name}</span>
                    {n ? <span className="-mt-2 text-xs text-ink-subtle">{n} {n === 1 ? 'item' : 'items'}</span> : null}
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>

        {/* Solar kits */}
        {home.kits.length > 0 && (
          <section className="-mx-4 bg-gradient-to-b from-amber-50 to-white px-4 py-10 sm:mx-0 sm:rounded-3xl sm:px-8" aria-labelledby="kits-heading">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="text-sm font-bold uppercase tracking-wider text-amber-700">Complete solar systems</p>
                <h2 id="kits-heading" className="mt-1 text-2xl font-extrabold tracking-tight sm:text-3xl">
                  Ready-to-install solar kits
                </h2>
                <p className="mt-1 max-w-2xl text-ink-muted">Inverter, panels and batteries that work together, at one bundle price.</p>
              </div>
              <ButtonLink href="/shop/solar-calculator" variant="secondary">
                Find my kit size
              </ButtonLink>
            </div>
            <ul className="shop-scroll-x -mx-4 mt-6 flex gap-4 overflow-x-auto px-4 pb-2 md:mx-0 md:grid md:grid-cols-2 md:overflow-visible md:px-0 lg:grid-cols-3">
              {home.kits.map((k) => (
                <li key={k.id} className="w-[85%] shrink-0 md:w-auto">
                  <KitCard kit={k} />
                </li>
              ))}
            </ul>
          </section>
        )}

        {dealsRail && (
          <div className="pt-6">
            <ProductRail title="Deals of the week" products={dealProducts} href="/shop/search?on_sale=1" />
          </div>
        )}

        {fullRails.map((r) => (
          <ProductRail key={r.key} title={`Popular in ${r.name}`} products={r.products} href={`/shop/${r.key}`} />
        ))}

        {leftovers.length > 0 && (
          <section className="py-6" aria-labelledby="more-heading">
            <h2 id="more-heading" className="mb-3 text-xl font-bold">
              {fullRails.length ? 'More to explore' : 'Featured products'}
            </h2>
            {/* Whole rows only (4 per row on desktop, 2 on mobile) so the grid never ends ragged. */}
            <ProductGrid products={leftovers.slice(0, leftovers.length >= 4 ? Math.min(12, leftovers.length - (leftovers.length % 4)) : leftovers.length)} />
          </section>
        )}

        {/* Reviews (real, approved only) */}
        {reviews.highlights.length >= 2 && (
          <section className="py-10" aria-labelledby="reviews-heading">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <h2 id="reviews-heading" className="text-2xl font-extrabold tracking-tight">
                What customers say
              </h2>
              {reviews.average !== null && (
                <p className="flex items-center gap-2 text-sm text-ink-muted">
                  <Stars rating={reviews.average} /> {reviews.average} average · {reviews.count} reviews
                </p>
              )}
            </div>
            <ul className="mt-5 grid gap-4 md:grid-cols-3">
              {reviews.highlights.slice(0, 3).map((r, i) => (
                <li key={i} className="flex flex-col rounded-2xl border border-line bg-white p-5">
                  <Stars rating={r.rating} />
                  <blockquote className="mt-3 flex-1 text-ink">“{r.comment}”</blockquote>
                  <p className="mt-4 text-sm">
                    <strong>{r.name}</strong>
                    {r.verified && <span className="ml-2 rounded bg-green-50 px-1.5 py-0.5 text-xs font-semibold text-success">Verified buyer</span>}
                  </p>
                  <Link href={`/shop/p/${r.product_slug}`} className="text-sm text-brand-700 hover:underline">
                    {r.product_name}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* Brands */}
        {home.brands.length >= 4 && (
          <section className="py-6" aria-labelledby="brands-heading">
            <h2 id="brands-heading" className="text-xl font-bold">
              Top brands
            </h2>
            <ul className="mt-4 flex flex-wrap gap-2">
              {home.brands.map((b) => (
                <li key={b.name}>
                  <Link
                    href={`/shop/search?brand=${encodeURIComponent(b.name)}`}
                    className="inline-flex h-11 items-center rounded-xl border border-line bg-white px-4 text-sm font-bold tracking-wide hover:border-brand-300 hover:text-brand-700"
                  >
                    {b.name}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        <RecentlyViewed />

        <section className="my-10 grid gap-6 overflow-hidden rounded-3xl bg-gradient-to-br from-brand-700 to-brand-950 p-6 text-white sm:p-10 lg:grid-cols-2 lg:items-center">
          <div>
            <h2 className="text-2xl font-extrabold sm:text-3xl">Not sure what you need?</h2>
            <p className="mt-2 text-brand-100">Tell us what you want to power and our team will recommend the right system.</p>
          </div>
          <div className="flex flex-wrap gap-3 lg:justify-end">
            <ButtonLink href="/shop/solar-calculator" size="lg" className="bg-white text-brand-800 hover:bg-brand-50">
              Use the solar calculator
            </ButtonLink>
            <ButtonLink href="/shop/track-order" size="lg" variant="ghost" className="text-white ring-1 ring-white/30 hover:bg-white/10">
              Track an order
            </ButtonLink>
          </div>
        </section>
      </div>

      <JsonLd
        data={{
          '@context': 'https://schema.org',
          '@type': 'WebSite',
          name: SHOP_NAME,
          url: `${SITE_URL}/shop`,
          potentialAction: {
            '@type': 'SearchAction',
            target: { '@type': 'EntryPoint', urlTemplate: `${SITE_URL}/shop/search?q={search_term_string}` },
            'query-input': 'required name=search_term_string',
          },
        }}
      />
    </div>
  );
}
