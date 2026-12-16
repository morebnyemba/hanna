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
  /** Self-hosted lifestyle photo (public/shop/stock, Unsplash License). Department imagery only, never a product photo. */
  photo: string;
  /** Icon name from _ui/Icon. */
  icon: string;
  /** Literal Tailwind classes (kept literal so Tailwind can see them). */
  accent: { soft: string; text: string; gradient: string };
}

export const SECTIONS: SectionMeta[] = [
  {
    key: 'solar',
    photo: '/shop/stock/solar.jpg',
    icon: 'sun',
    accent: { soft: 'bg-amber-50', text: 'text-amber-700', gradient: 'from-amber-100 via-orange-50 to-white' },
    name: 'Solar',
    title: 'Solar Panels, Inverters & Batteries',
    tagline: 'Power that keeps the lights on',
    description: 'Solar panels, inverters, lithium batteries and complete solar kits, with professional installation and warranty.',
  },
  {
    key: 'appliances',
    photo: '/shop/stock/appliances.jpg',
    icon: 'fridge',
    accent: { soft: 'bg-sky-50', text: 'text-sky-700', gradient: 'from-sky-100 via-cyan-50 to-white' },
    name: 'Appliances',
    title: 'Home Appliances',
    tagline: 'Everything for a modern home',
    description: 'Fridges, freezers, stoves, washing machines, microwaves and small kitchen appliances, delivered and backed by warranty.',
  },
  {
    key: 'phones',
    photo: '/shop/stock/phones.jpg',
    icon: 'phone',
    accent: { soft: 'bg-violet-50', text: 'text-violet-700', gradient: 'from-violet-100 via-fuchsia-50 to-white' },
    name: 'Phones',
    title: 'Phones & Tablets',
    tagline: 'Smartphones, tablets & accessories',
    description: 'Genuine smartphones and tablets plus chargers, cases, earphones and power banks, with warranty.',
  },
  {
    key: 'starlink',
    photo: '/shop/stock/starlink.jpg',
    icon: 'satellite',
    accent: { soft: 'bg-slate-100', text: 'text-slate-700', gradient: 'from-slate-200 via-slate-50 to-white' },
    name: 'Starlink',
    title: 'Starlink Kits & Installation',
    tagline: 'High-speed internet anywhere',
    description: 'Starlink kits, mounts and accessories, with installation across Zimbabwe.',
  },
  {
    key: 'tech',
    photo: '/shop/stock/tech.jpg',
    icon: 'laptop',
    accent: { soft: 'bg-emerald-50', text: 'text-emerald-700', gradient: 'from-emerald-100 via-teal-50 to-white' },
    name: 'Tech',
    title: 'Computers & Electronics',
    tagline: 'Laptops, networking & smart home',
    description: 'Laptops, monitors, printers, networking gear, speakers and smart home devices.',
  },
  {
    key: 'furniture',
    photo: '/shop/stock/furniture.jpg',
    icon: 'sofa',
    accent: { soft: 'bg-rose-50', text: 'text-rose-700', gradient: 'from-rose-100 via-orange-50 to-white' },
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
