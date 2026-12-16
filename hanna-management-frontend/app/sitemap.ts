import type { MetadataRoute } from 'next';
import { SITE_URL } from './shop/_lib/format';
import { SECTIONS } from './shop/_lib/sections';
import { getSitemapEntries } from './shop/_lib/server';

export const revalidate = 3600;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const now = new Date();
  const entries: MetadataRoute.Sitemap = [
    { url: `${SITE_URL}/shop`, lastModified: now, changeFrequency: 'daily', priority: 1 },
    { url: `${SITE_URL}/shop/solar-calculator`, changeFrequency: 'monthly', priority: 0.6 },
    { url: `${SITE_URL}/shop/track-order`, changeFrequency: 'yearly', priority: 0.2 },
  ];
  for (const s of SECTIONS) {
    entries.push({ url: `${SITE_URL}/shop/${s.key}`, lastModified: now, changeFrequency: 'daily', priority: 0.9 });
    for (const c of s.collections || []) {
      entries.push({ url: `${SITE_URL}/shop/${s.key}/${c.key}`, changeFrequency: 'weekly', priority: 0.7 });
    }
  }
  try {
    const data = await getSitemapEntries();
    for (const p of data.products) {
      entries.push({
        url: `${SITE_URL}/shop/p/${p.slug}`,
        lastModified: p.updated_at ? new Date(p.updated_at) : undefined,
        changeFrequency: 'weekly',
        priority: 0.8,
      });
    }
  } catch (err) {
    console.error('[sitemap] product entries unavailable', err);
  }
  return entries;
}
