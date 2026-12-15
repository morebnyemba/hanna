import CategoryShopLayout from '../_components/CategoryShopLayout';
import { PHONES_CONFIG } from '../_config/categories';

export const metadata = { title: 'Phones & Tablets — Hanna Shop' };

export default function PhonesPage() {
  return <CategoryShopLayout config={PHONES_CONFIG} />;
}
