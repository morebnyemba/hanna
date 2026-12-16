import type { Metadata } from 'next';
import { ListingView } from '../_catalog/ListingView';
import { parseListingQuery } from '../_lib/listing';
import { getListingSafe } from '../_lib/server';

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const query = parseListingQuery(await searchParams);
  return {
    title: query.q ? `Search: ${query.q}` : query.on_sale ? 'Deals' : 'All products',
    robots: { index: false, follow: true },
    alternates: { canonical: '/shop/search' },
  };
}

export default async function SearchPage({ searchParams }: Props) {
  const query = parseListingQuery(await searchParams);
  const data = await getListingSafe(query);
  const title = query.q ? `Results for “${query.q}”` : query.on_sale ? 'Deals' : 'All products';
  return (
    <ListingView
      base="/shop/search"
      title={title}
      intro={query.on_sale && !query.q ? 'Discounted products across every department, while stock lasts.' : undefined}
      breadcrumbs={[{ label: query.q ? 'Search' : title }]}
      query={query}
      data={data}
      apiParams={{}}
      listName={query.q ? 'Search results' : title}
    />
  );
}
