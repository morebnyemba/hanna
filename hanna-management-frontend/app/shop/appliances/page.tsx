import CategoryShopLayout from '../_components/CategoryShopLayout';
import { APPLIANCES_CONFIG } from '../_config/categories';

export const metadata = { title: 'Appliances — Hanna Shop' };

export default function AppliancesPage() {
  return <CategoryShopLayout config={APPLIANCES_CONFIG} />;
}
