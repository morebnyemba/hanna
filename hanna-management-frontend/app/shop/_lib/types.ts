export type StockStatus = 'in_stock' | 'low_stock' | 'out_of_stock';

export interface ProductImage {
  url: string;
  alt: string;
}

export interface ProductCardData {
  id: number;
  slug: string;
  name: string;
  brand: string;
  sku: string;
  summary: string;
  price: string | null;
  compare_at_price: string | null;
  discount_percent: number | null;
  currency: string;
  stock_status: StockStatus;
  stock_left: number | null;
  section: string | null;
  category: { id: number; name: string } | null;
  image: ProductImage | null;
  tags: { name: string; slug: string; color: string }[];
  rating: number | null;
  review_count: number;
  has_variants: boolean;
  featured: boolean;
  product_type: string;
}

export interface ProductVariant {
  id: number;
  name: string;
  attributes: Record<string, string>;
  price: string | null;
  stock_status: StockStatus;
  stock_left: number | null;
  image: string | null;
}

export interface ProductDetail extends ProductCardData {
  description: string;
  images: ProductImage[];
  variants: ProductVariant[];
  specs: { label: string; value: string }[];
  breadcrumbs: { id: number; name: string; slug: string; section: string | null }[];
  warranty: { label: string; days: number; terms: string } | null;
  reviews: { name: string; rating: number; comment: string; verified: boolean; date: string }[];
  related: ProductCardData[];
  compatible: ProductCardData[];
  updated_at: string | null;
}

export interface Facets {
  categories: { slug: string; name: string; count: number }[];
  brands: { name: string; count: number }[];
  price: { min: string | null; max: string | null };
  in_stock_count: number;
  on_sale_count: number;
}

export interface ListingResponse {
  count: number;
  page: number;
  pages: number;
  page_size: number;
  sort: string;
  results: ProductCardData[];
  facets: Facets;
}

export interface SectionSummary {
  key: string;
  name: string;
  description: string;
  count: number;
  categories: { slug: string; name: string; count: number }[];
  collections: { key: string; name: string }[];
}

export interface CartLine {
  id: number;
  product_id: number;
  variant_id: number | null;
  slug: string;
  name: string;
  variant_name: string | null;
  sku: string;
  image: string | null;
  unit_price: string;
  quantity: number;
  line_total: string;
  stock_status: StockStatus;
  max_quantity: number;
  issue: string | null;
  category: string | null;
  brand: string;
}

export interface Cart {
  id: number;
  items: CartLine[];
  item_count: number;
  currency: string;
  subtotal: string;
  discount: string;
  total: string;
  coupon: { code: string; description: string } | null;
  can_checkout: boolean;
}

export interface DeliveryZone {
  id: number;
  name: string;
  description: string;
  fee: string;
  free_over: string | null;
  estimated_days: string;
}

export interface PickupLocation {
  id: number;
  name: string;
  address: string;
  opening_hours: string;
  phone: string;
}

export interface CheckoutOptions {
  delivery_zones: DeliveryZone[];
  pickup_locations: PickupLocation[];
  stock_hold_minutes: number;
  payment_methods: { key: string; name: string }[];
}

export interface OrderSummary {
  order_number: string;
  state: 'awaiting_payment' | 'paid' | 'dispatched' | 'expired';
  payment_status: string;
  created_at: string;
  reservation_expires_at: string | null;
  currency: string;
  subtotal: string;
  discount: string;
  delivery_fee: string;
  total: string;
  items: { name: string; sku: string; quantity: number; unit_price: string; total: string; product_id: number | null }[];
  delivery_method: 'delivery' | 'collection' | '';
  delivery_zone: string | null;
  delivery_estimate: string | null;
  pickup_location: { name: string; address: string; opening_hours: string } | null;
  dispatch_date: string | null;
  tracking_number: string | null;
  latest_payment: { reference: string; status: string; method: string } | null;
  contact_name?: string;
  contact_phone?: string;
  contact_email?: string;
  delivery_address?: string;
  delivery_city?: string;
  preferred_delivery_time?: string;
}

export interface SolarKit {
  id: number;
  name: string;
  system_size: string;
  description: string;
  price: string;
  currency: string;
  parts_total: string | null;
  saving: string | null;
  image: ProductImage | null;
  items: { name: string; quantity: number; slug: string | null }[];
}

export interface HomeData {
  sections: { key: string; image: ProductImage | null }[];
  kits: SolarKit[];
  brands: { name: string; count: number }[];
  reviews: {
    average: number | null;
    count: number;
    highlights: { name: string; rating: number; comment: string; verified: boolean; product_name: string; product_slug: string }[];
  };
}
