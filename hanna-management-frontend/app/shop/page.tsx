import Link from 'next/link';
import { JsonLd } from './_catalog/JsonLd';
import { ProductRail } from './_catalog/ProductCard';
import { SITE_URL, SHOP_NAME } from './_lib/format';
import { SECTIONS } from './_lib/sections';
import { getListingSafe, getSections } from './_lib/server';
import { RecentlyViewed } from './_product/RecentlyViewed';
import { ButtonLink } from './_ui/Button';
import { Icon } from './_ui/Icon';

const TRUST = [
  { icon: 'truck', title: 'Delivery across Zimbabwe', body: 'Or collect free from our store' },
  { icon: 'shield', title: 'Warranty on every product', body: 'Registered when your order ships' },
  { icon: 'lock', title: 'Secure mobile payments', body: 'EcoCash, InnBucks, O’mari, Telecash' },
  { icon: 'wrench', title: 'Professional installation', body: 'Solar and Starlink, done right' },
];

export default async function ShopHome() {
  const [summaries, deals, ...rails] = await Promise.all([
    getSections(),
    getListingSafe({ on_sale: true, sort: 'featured', page_size: 12 }),
    ...SECTIONS.map((s) => getListingSafe({ section: s.key, sort: 'featured', in_stock: true, page_size: 8 })),
  ]);
  const counts = new Map(summaries.map((s) => [s.key, s.count]));

  return (
    <div>
      <section className="bg-gradient-to-br from-brand-50 via-white to-white">
        <div className="mx-auto grid max-w-7xl gap-8 px-4 py-10 sm:py-14 lg:grid-cols-[1.2fr_1fr] lg:items-center">
          <div>
            <p className="text-sm font-semibold uppercase tracking-wide text-brand-700">Solar · Appliances · Phones · More</p>
            <h1 className="mt-3 text-3xl font-extrabold leading-tight tracking-tight text-ink sm:text-5xl">
              Everything for your home, delivered across Zimbabwe
            </h1>
            <p className="mt-4 max-w-xl text-lg text-ink-muted">
              Genuine products with warranty, honest prices in USD, and payment from your phone in seconds.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <ButtonLink href="/shop/solar" size="lg">
                Shop solar
              </ButtonLink>
              <ButtonLink href="/shop/solar-calculator" size="lg" variant="secondary">
                Size my solar system
              </ButtonLink>
            </div>
          </div>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Departments">
            {SECTIONS.map((s) => (
              <li key={s.key}>
                <Link
                  href={`/shop/${s.key}`}
                  className="group flex h-full flex-col rounded-2xl border border-line bg-white p-4 transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-md"
                >
                  <span className="text-base font-bold text-ink group-hover:text-brand-700">{s.name}</span>
                  <span className="mt-1 line-clamp-2 text-xs text-ink-muted">{s.tagline}</span>
                  {counts.get(s.key) ? (
                    <span className="mt-auto pt-3 text-xs font-medium text-ink-subtle">{counts.get(s.key)} {counts.get(s.key) === 1 ? 'product' : 'products'}</span>
                  ) : null}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section aria-label="Why shop with us" className="border-y border-line bg-white">
        <ul className="mx-auto grid max-w-7xl grid-cols-1 gap-4 px-4 py-5 sm:grid-cols-2 lg:grid-cols-4">
          {TRUST.map((t) => (
            <li key={t.title} className="flex items-start gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-brand-50 text-brand-700">
                <Icon name={t.icon} />
              </span>
              <span>
                <strong className="block text-sm">{t.title}</strong>
                <span className="text-sm text-ink-muted">{t.body}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <div className="mx-auto max-w-7xl px-4 py-6">
        {deals && <ProductRail title="Deals" products={deals.results} href="/shop/search?on_sale=1" />}
        {SECTIONS.map((s, i) => {
          const data = rails[i];
          return data ? <ProductRail key={s.key} title={`Popular in ${s.name}`} products={data.results} href={`/shop/${s.key}`} /> : null;
        })}
        <RecentlyViewed />

        <section className="my-8 grid gap-6 rounded-3xl bg-ink p-6 text-white sm:p-10 lg:grid-cols-2 lg:items-center">
          <div>
            <h2 className="text-2xl font-extrabold">Not sure what you need?</h2>
            <p className="mt-2 text-white/80">
              Tell us what you want to power and we’ll recommend a solar system, or chat to our team about any product.
            </p>
          </div>
          <div className="flex flex-wrap gap-3 lg:justify-end">
            <ButtonLink href="/shop/solar-calculator" size="lg">
              Use the solar calculator
            </ButtonLink>
            <ButtonLink href="/shop/track-order" size="lg" variant="secondary">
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
