/**
 * Static department metadata for navigation, page headings and SEO. Product
 * membership is decided by the backend (category tree + keyword fallback);
 * this file only says how each department is presented.
 */
export type SectionKey = 'solar' | 'appliances' | 'phones' | 'starlink' | 'tech' | 'furniture';

export interface SectionMeta {
  key: SectionKey;
  name: string;
  title: string;
  tagline: string;
  description: string;
  collections?: { key: string; name: string; description: string }[];
}

export const SECTIONS: SectionMeta[] = [
  {
    key: 'solar',
    name: 'Solar',
    title: 'Solar Panels, Inverters & Batteries',
    tagline: 'Power that keeps the lights on',
    description: 'Solar panels, inverters, lithium batteries and complete solar kits, with professional installation and warranty.',
  },
  {
    key: 'appliances',
    name: 'Appliances',
    title: 'Home Appliances',
    tagline: 'Everything for a modern home',
    description: 'Fridges, freezers, stoves, washing machines, microwaves and small kitchen appliances, delivered and backed by warranty.',
  },
  {
    key: 'phones',
    name: 'Phones',
    title: 'Phones & Tablets',
    tagline: 'Smartphones, tablets & accessories',
    description: 'Genuine smartphones and tablets plus chargers, cases, earphones and power banks, with warranty.',
  },
  {
    key: 'starlink',
    name: 'Starlink',
    title: 'Starlink Kits & Installation',
    tagline: 'High-speed internet anywhere',
    description: 'Starlink kits, mounts and accessories, with installation across Zimbabwe.',
  },
  {
    key: 'tech',
    name: 'Tech',
    title: 'Computers & Electronics',
    tagline: 'Laptops, networking & smart home',
    description: 'Laptops, monitors, printers, networking gear, speakers and smart home devices.',
  },
  {
    key: 'furniture',
    name: 'Furniture',
    title: 'Furniture',
    tagline: 'Fitted, bedroom, kitchen & luxury pieces',
    description: 'Fitted wardrobes, bedroom suites, kitchen units and luxury pieces, made to last.',
    collections: [
      { key: 'fitted', name: 'Fitted', description: 'Built-in wardrobes, closets and storage made to measure.' },
      { key: 'bedroom', name: 'Bedroom', description: 'Beds, headboards, dressers and bedside tables.' },
      { key: 'kitchen', name: 'Kitchen', description: 'Kitchen cabinets, islands, pantries and cupboards.' },
      { key: 'luxury', name: 'Luxury', description: 'Executive, designer and handcrafted statement pieces.' },
    ],
  },
];

export const SECTION_KEYS = SECTIONS.map((s) => s.key);

export function sectionMeta(key: string | null | undefined): SectionMeta | undefined {
  return SECTIONS.find((s) => s.key === key);
}
