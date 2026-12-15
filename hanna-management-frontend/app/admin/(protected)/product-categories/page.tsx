'use client';

import { useEffect, useMemo, useState } from 'react';
import { FiList, FiPlus, FiTrash2, FiAlertCircle, FiCheckCircle, FiX } from 'react-icons/fi';
import { useAuthStore } from '@/app/store/authStore';
import Link from 'next/link';
import ActionButtons from '@/app/components/shared/ActionButtons';
import apiClient from '@/app/lib/apiClient';
import { extractErrorMessage } from '@/app/lib/apiUtils';
import {
  bulkDeleteCategories,
  SHOP_SECTION_LABELS,
  type CategoryBulkDeleteResult,
} from '@/app/lib/bulkActions';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';

interface ProductCategory {
  id: number;
  name: string;
  description: string | null;
  parent: number | null;
  /** Shop section this category belongs to via its root ancestor, or null. */
  section?: string | null;
}

interface ShopSection {
  key: string;
  name: string;
  category_id: number | null;
  category_name: string | null;
}

interface Paginated<T> { results: T[]; next: string | null }

const SkeletonRow = () => (
  <tr className="animate-pulse">
    {[1, 2, 3, 4, 5, 6].map(i => (
      <td key={i} className="px-6 py-4 whitespace-nowrap">
        <div className="h-4 bg-gray-200 rounded w-3/4"></div>
      </td>
    ))}
  </tr>
);

function toRelative(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.pathname + parsed.search;
  } catch {
    return url;
  }
}

export default function ProductCategoriesPage() {
  const [categories, setCategories] = useState<ProductCategory[]>([]);
  const [sections, setSections] = useState<ShopSection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [creatingSections, setCreatingSections] = useState(false);

  const [deleteIds, setDeleteIds] = useState<number[] | null>(null);
  const [preview, setPreview] = useState<CategoryBulkDeleteResult | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const { accessToken } = useAuthStore();

  const byId = useMemo(() => new Map(categories.map(c => [c.id, c])), [categories]);
  const missingSections = sections.filter(s => s.category_id === null);

  const fetchAll = async () => {
    setLoading(true);
    try {
      const all: ProductCategory[] = [];
      let url: string | null = '/crm-api/products/categories/';
      while (url) {
        const res: { data: Paginated<ProductCategory> | ProductCategory[] } = await apiClient.get(url);
        const items = Array.isArray(res.data) ? res.data : res.data.results || [];
        all.push(...items);
        url = Array.isArray(res.data) ? null : toRelative(res.data.next);
      }
      setCategories(all.sort((a, b) => a.name.localeCompare(b.name)));
      setSelected(new Set());
      const sec = await apiClient.get<ShopSection[]>('/crm-api/products/categories/sections/');
      setSections(sec.data);
    } catch (err: unknown) {
      setError(extractErrorMessage(err, 'Failed to fetch categories.'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (accessToken) {
      fetchAll();
    }
  }, [accessToken]);

  const createMissingSections = async () => {
    setCreatingSections(true);
    setError(null);
    try {
      const res = await apiClient.post<Array<{ name: string; status: string; detail: string }>>(
        '/crm-api/products/categories/sections/create-missing/',
      );
      const created = res.data.filter(r => r.status === 'created').map(r => r.name);
      const nested = res.data.filter(r => r.status === 'nested');
      let msg = created.length
        ? `Created ${created.join(', ')}. Now move or create categories under them.`
        : 'No new sections were needed.';
      if (nested.length) msg += ` Note: ${nested.map(r => `"${r.name}" is ${r.detail}`).join(' ')}`;
      setNotice(msg);
      await fetchAll();
    } catch (err: unknown) {
      setError(extractErrorMessage(err, 'Failed to create section categories.'));
    } finally {
      setCreatingSections(false);
    }
  };

  const toggle = (id: number) => setSelected(prev => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const allSelected = categories.length > 0 && categories.every(c => selected.has(c.id));
  const toggleAll = () => setSelected(allSelected ? new Set() : new Set(categories.map(c => c.id)));

  const openDeletePreview = async (ids: number[]) => {
    setDeleteIds(ids);
    setPreview(null);
    setPreviewLoading(true);
    try {
      setPreview(await bulkDeleteCategories(ids, true));
    } catch (err: unknown) {
      setDeleteIds(null);
      setError(extractErrorMessage(err, 'Could not prepare delete.'));
    } finally {
      setPreviewLoading(false);
    }
  };

  const closeDialog = () => {
    if (isDeleting) return;
    setDeleteIds(null);
    setPreview(null);
  };

  const confirmDelete = async () => {
    if (!deleteIds) return;
    setIsDeleting(true);
    try {
      const result = await bulkDeleteCategories(deleteIds, false);
      setNotice(`${result.deleted.length} categor${result.deleted.length === 1 ? 'y' : 'ies'} deleted.`);
      setDeleteIds(null);
      setPreview(null);
      await fetchAll();
    } catch (err: unknown) {
      setError(extractErrorMessage(err, 'Failed to delete categories.'));
      setDeleteIds(null);
      setPreview(null);
      fetchAll();
    } finally {
      setIsDeleting(false);
    }
  };

  const fx = preview?.side_effects;

  return (
    <>
      <div className="mb-6 flex justify-between items-center gap-3 flex-wrap">
        <h1 className="text-2xl sm:text-3xl font-bold text-gray-900 flex items-center">
          <FiList className="mr-3" />
          Product Categories
        </h1>
        <div className="flex gap-2">
          {selected.size > 0 && (
            <Button variant="destructive" onClick={() => openDeletePreview(Array.from(selected))}>
              <FiTrash2 className="mr-2" /> Delete {selected.size}
            </Button>
          )}
          <Link href="/admin/product-categories/create">
            <span className="flex items-center justify-center px-4 py-2 bg-purple-600 text-white rounded-md hover:bg-purple-700 transition">
              <FiPlus className="mr-2" />
              Create Category
            </span>
          </Link>
        </div>
      </div>

      {error && (
        <div className="mb-4 p-4 rounded-lg bg-red-50 border border-red-200 flex items-center gap-3">
          <FiAlertCircle className="w-5 h-5 text-red-600 shrink-0" />
          <span className="text-red-700 flex-1">{error}</span>
          <button onClick={() => setError(null)} aria-label="Dismiss"><FiX className="text-red-500" /></button>
        </div>
      )}
      {notice && (
        <div className="mb-4 p-4 rounded-lg bg-green-50 border border-green-200 flex items-center gap-3">
          <FiCheckCircle className="w-5 h-5 text-green-600 shrink-0" />
          <span className="text-green-800 flex-1">{notice}</span>
          <button onClick={() => setNotice(null)} aria-label="Dismiss"><FiX className="text-green-600" /></button>
        </div>
      )}

      {!loading && missingSections.length > 0 && (
        <div className="mb-4 p-4 rounded-lg bg-blue-50 border border-blue-200 flex flex-col sm:flex-row sm:items-center gap-3">
          <div className="text-sm text-blue-900 flex-1">
            <p className="font-semibold">Shop sections without a category: {missingSections.map(s => s.name).join(', ')}</p>
            <p className="text-blue-800 mt-1">
              Each shop section (Solar, Appliances, Phones, …) is a top-level category. Products in that category
              — or any sub-category under it, e.g. Appliances → Fridges — appear on that section&apos;s shop page.
            </p>
          </div>
          <Button onClick={createMissingSections} disabled={creatingSections}>
            {creatingSections ? 'Creating…' : 'Create them'}
          </Button>
        </div>
      )}

      <div className="bg-white p-4 sm:p-6 rounded-lg shadow-md border border-gray-200">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th scope="col" className="px-4 py-3 w-8">
                  <input type="checkbox" className="w-4 h-4" checked={allSelected} onChange={toggleAll} aria-label="Select all" />
                </th>
                <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Name</th>
                <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Parent</th>
                <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Shop Section</th>
                <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Description</th>
                <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Actions</th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {loading ? (
                <>
                  <SkeletonRow />
                  <SkeletonRow />
                  <SkeletonRow />
                </>
              ) : (
                categories.map((category) => (
                  <tr key={category.id} className={selected.has(category.id) ? 'bg-blue-50/60' : ''}>
                    <td className="px-4 py-4">
                      <input
                        type="checkbox"
                        className="w-4 h-4"
                        checked={selected.has(category.id)}
                        onChange={() => toggle(category.id)}
                        aria-label={`Select ${category.name}`}
                      />
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">{category.name}</td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      {category.parent ? byId.get(category.parent)?.name ?? '—' : <span className="text-gray-400">Top level</span>}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm">
                      {category.section ? (
                        <span className="inline-flex px-2 py-0.5 rounded-full text-xs bg-blue-50 text-blue-800 border border-blue-200">
                          {SHOP_SECTION_LABELS[category.section] ?? category.section}
                        </span>
                      ) : (
                        <span className="text-gray-400">—</span>
                      )}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500 max-w-md truncate">{category.description}</td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      <ActionButtons
                        entityId={category.id}
                        editPath={`/admin/product-categories/${category.id}`}
                        onDelete={() => openDeletePreview([category.id])}
                        showView={false}
                      />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <Dialog open={deleteIds !== null} onOpenChange={open => { if (!open) closeDialog(); }}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>
              Delete {deleteIds?.length ?? 0} categor{deleteIds?.length === 1 ? 'y' : 'ies'}?
            </DialogTitle>
          </DialogHeader>
          {previewLoading || !fx ? (
            <p className="text-sm text-gray-500 py-4">Checking what this affects…</p>
          ) : (
            <div className="space-y-2 text-sm">
              <p>Products are <strong>not</strong> deleted.</p>
              <ul className="list-disc pl-5 space-y-1">
                <li>{fx.products_uncategorised} product(s) will become uncategorised.</li>
                {fx.subcategories_moved_to_top_level > 0 && (
                  <li>{fx.subcategories_moved_to_top_level} sub-categor{fx.subcategories_moved_to_top_level === 1 ? 'y' : 'ies'} will move to the top level.</li>
                )}
                {fx.warranty_rules_deleted > 0 && (
                  <li className="text-red-700">{fx.warranty_rules_deleted} category warranty rule(s) will be deleted.</li>
                )}
                {fx.shop_sections_removed.length > 0 && (
                  <li className="text-red-700">
                    Shop section(s) {fx.shop_sections_removed.map(s => SHOP_SECTION_LABELS[s] ?? s).join(', ')} will lose their category;
                    their products will only appear there by keyword matching.
                  </li>
                )}
              </ul>
              <p className="text-xs text-gray-500">This cannot be undone.</p>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={closeDialog} disabled={isDeleting}>Cancel</Button>
            <Button variant="destructive" onClick={confirmDelete} disabled={isDeleting || previewLoading || !preview}>
              {isDeleting ? 'Deleting…' : 'Delete'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
