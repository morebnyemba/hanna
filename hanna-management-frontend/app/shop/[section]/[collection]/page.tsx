import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { ListingView } from '../../_catalog/ListingView';
import { hasFilters, parseListingQuery } from '../../_lib/listing';
import { SECTIONS, sectionMeta } from '../../_lib/sections';
import { getListingSafe } from '../../_lib/server';

type Props = {
  params: Promise<{ section: string; collection: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export function generateStaticParams() {
  return SECTIONS.flatMap((s) => (s.collections || []).map((c) => ({ section: s.key, collection: c.key })));
}

export const dynamicParams = false;

function resolve(section: string, collection: string) {
  const meta = sectionMeta(section);
  const col = meta?.collections?.find((c) => c.key === collection);
  return meta && col ? { meta, col } : null;
}

export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const { section, collection } = await params;
  const found = resolve(section, collection);
  if (!found) return {};
  const query = parseListingQuery(await searchParams);
  const title = `${found.col.name} ${found.meta.name}`;
  return {
    title,
    description: found.col.description,
    alternates: { canonical: `/shop/${section}/${collection}` },
    robots: hasFilters(query) || query.sort ? { index: false, follow: true } : undefined,
  };
}

export default async function CollectionPage({ params, searchParams }: Props) {
  const { section, collection } = await params;
  const found = resolve(section, collection);
  if (!found) notFound();
  const query = parseListingQuery(await searchParams);
  const data = await getListingSafe({ ...query, section, collection });
  return (
    <ListingView
      base={`/shop/${section}/${collection}`}
      title={`${found.col.name} ${found.meta.name}`}
      intro={found.col.description}
      breadcrumbs={[{ label: found.meta.name, href: `/shop/${section}` }, { label: found.col.name }]}
      query={query}
      data={data}
      apiParams={{ section, collection }}
      section={section}
      listName={`${found.meta.name} / ${found.col.name}`}
    />
  );
}
