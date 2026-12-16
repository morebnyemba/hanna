import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { ListingView } from '../_catalog/ListingView';
import { hasFilters, listingHref, parseListingQuery } from '../_lib/listing';
import { SECTION_KEYS, sectionMeta } from '../_lib/sections';
import { getListingSafe } from '../_lib/server';

type Props = {
  params: Promise<{ section: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export function generateStaticParams() {
  return SECTION_KEYS.map((section) => ({ section }));
}

export const dynamicParams = false;

export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const { section } = await params;
  const meta = sectionMeta(section);
  if (!meta) return {};
  const query = parseListingQuery(await searchParams);
  const base = `/shop/${section}`;
  return {
    title: meta.title,
    description: meta.description,
    alternates: { canonical: query.page ? listingHref(base, { page: query.page }) : base },
    // Filtered combinations are endless: let them be followed, not indexed.
    robots: hasFilters(query) || query.sort ? { index: false, follow: true } : undefined,
    openGraph: { title: `${meta.title} | Hanna Shop`, description: meta.description, url: base },
  };
}

export default async function SectionPage({ params, searchParams }: Props) {
  const { section } = await params;
  const meta = sectionMeta(section);
  if (!meta) notFound();
  const query = parseListingQuery(await searchParams);
  const data = await getListingSafe({ ...query, section });
  return (
    <ListingView
      base={`/shop/${section}`}
      title={meta.title}
      intro={meta.description}
      breadcrumbs={[{ label: meta.name }]}
      query={query}
      data={data}
      apiParams={{ section }}
      section={section}
      listName={meta.name}
    >
      {meta.collections && (
        <ul className="mt-4 flex flex-wrap gap-2" aria-label={`${meta.name} collections`}>
          {meta.collections.map((c) => (
            <li key={c.key}>
              <Link href={`/shop/${section}/${c.key}`} className="inline-flex h-10 items-center rounded-full border border-line bg-white/80 px-4 text-sm font-medium hover:border-brand-300 hover:bg-white">
                {c.name}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </ListingView>
  );
}
