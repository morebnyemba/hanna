import apiClient from '@/app/lib/apiClient';

/** Server-side cap on ids per bulk request (BULK_MAX_IDS in products_and_services/views.py). */
export const BULK_CHUNK_SIZE = 500;

export interface BulkProtectedEntry {
  id: number;
  name: string;
  reason: string;
}

export interface ProductBulkDeleteResult {
  dry_run: boolean;
  deleted: number[];
  archived: BulkProtectedEntry[];
  blocked: BulkProtectedEntry[];
  not_found: number[];
  side_effects: {
    removed_from_solar_packages: string[];
    warranty_rules_deleted: number;
    modules_deleted: string[];
  };
}

export interface CategoryBulkDeleteResult {
  dry_run: boolean;
  deleted: number[];
  not_found: number[];
  side_effects: {
    products_uncategorised: number;
    subcategories_moved_to_top_level: number;
    warranty_rules_deleted: number;
    shop_sections_removed: string[];
  };
}

function chunk<T>(items: T[], size = BULK_CHUNK_SIZE): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
  return out;
}

const uniq = <T,>(xs: T[]) => Array.from(new Set(xs));

/**
 * Bulk-delete products, archiving any that order history / serialized stock
 * still reference. Chunks run sequentially so a failure stops further writes;
 * chunks already applied stay applied (each is its own server transaction).
 */
export async function bulkDeleteProducts(ids: number[], dryRun: boolean): Promise<ProductBulkDeleteResult> {
  const merged: ProductBulkDeleteResult = {
    dry_run: dryRun,
    deleted: [],
    archived: [],
    blocked: [],
    not_found: [],
    side_effects: { removed_from_solar_packages: [], warranty_rules_deleted: 0, modules_deleted: [] },
  };
  for (const part of chunk(ids)) {
    const { data } = await apiClient.post<ProductBulkDeleteResult>(
      '/crm-api/products/products/bulk-delete/',
      { ids: part, archive_protected: true, dry_run: dryRun },
    );
    merged.deleted.push(...data.deleted);
    merged.archived.push(...data.archived);
    merged.blocked.push(...data.blocked);
    merged.not_found.push(...data.not_found);
    merged.side_effects.removed_from_solar_packages = uniq([
      ...merged.side_effects.removed_from_solar_packages, ...data.side_effects.removed_from_solar_packages,
    ]);
    merged.side_effects.modules_deleted = uniq([
      ...merged.side_effects.modules_deleted, ...data.side_effects.modules_deleted,
    ]);
    merged.side_effects.warranty_rules_deleted += data.side_effects.warranty_rules_deleted;
  }
  return merged;
}

export type ProductBulkChanges = { category_id?: number | null; published?: boolean; featured?: boolean };

export async function bulkUpdateProducts(ids: number[], changes: ProductBulkChanges): Promise<number> {
  let updated = 0;
  for (const part of chunk(ids)) {
    const { data } = await apiClient.post<{ updated: number }>(
      '/crm-api/products/products/bulk-update/',
      { ids: part, changes },
    );
    updated += data.updated;
  }
  return updated;
}

export async function bulkDeleteCategories(ids: number[], dryRun: boolean): Promise<CategoryBulkDeleteResult> {
  const merged: CategoryBulkDeleteResult = {
    dry_run: dryRun,
    deleted: [],
    not_found: [],
    side_effects: {
      products_uncategorised: 0,
      subcategories_moved_to_top_level: 0,
      warranty_rules_deleted: 0,
      shop_sections_removed: [],
    },
  };
  for (const part of chunk(ids)) {
    const { data } = await apiClient.post<CategoryBulkDeleteResult>(
      '/crm-api/products/categories/bulk-delete/',
      { ids: part, dry_run: dryRun },
    );
    merged.deleted.push(...data.deleted);
    merged.not_found.push(...data.not_found);
    const s = merged.side_effects;
    s.products_uncategorised += data.side_effects.products_uncategorised;
    s.subcategories_moved_to_top_level += data.side_effects.subcategories_moved_to_top_level;
    s.warranty_rules_deleted += data.side_effects.warranty_rules_deleted;
    s.shop_sections_removed = uniq([...s.shop_sections_removed, ...data.side_effects.shop_sections_removed]);
  }
  return merged;
}

export const SHOP_SECTION_LABELS: Record<string, string> = {
  solar: 'Solar',
  appliances: 'Appliances',
  phones: 'Phones',
  starlink: 'Starlink',
  tech: 'Tech',
  furniture: 'Furniture',
};
