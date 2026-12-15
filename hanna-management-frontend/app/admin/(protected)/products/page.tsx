'use client';

import { useEffect, useMemo, useState, Component, ReactNode } from 'react';
import { Package, Plus, Edit2, Trash2, Download, X, AlertCircle, CheckCircle2, Eye, EyeOff, FolderInput } from 'lucide-react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog';
import apiClient from '@/app/lib/apiClient';
import { extractErrorMessage } from '@/app/lib/apiUtils';
import {
  bulkDeleteProducts,
  bulkUpdateProducts,
  SHOP_SECTION_LABELS,
  type ProductBulkChanges,
  type ProductBulkDeleteResult,
} from '@/app/lib/bulkActions';
import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import { format } from 'date-fns';

// Interfaces
interface PaginatedResponse<T> {
  results: T[];
  next: string | null;
  previous?: string | null;
  count?: number;
}

interface Product {
  id: number;
  name: string;
  sku: string;
  price: string;
  category: {
    id: number;
    name: string;
  } | null;
  /** Shop section derived from the category tree (solar, appliances, phones, ...). */
  section?: string | null;
  is_active: boolean;
  published?: boolean;
  description?: string;
  created_at?: string;
}

// Error Boundary
interface LocalErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
}

class LocalErrorBoundary extends Component<{ children: ReactNode }, LocalErrorBoundaryState> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): LocalErrorBoundaryState {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="p-4 rounded-lg bg-red-50 border border-red-200">
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
            <div>
              <h3 className="font-semibold text-red-800">Rendering Error</h3>
              <p className="text-sm text-red-700 mt-1">{this.state.error?.message}</p>
              {process.env.NODE_ENV === 'development' && (
                <pre className="text-xs text-red-600 mt-2 overflow-auto max-h-32">
                  {this.state.error?.stack}
                </pre>
              )}
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

// Helpers
function toRelative(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.pathname + parsed.search;
  } catch {
    return url;
  }
}

// Main Component
type SectionFilter = 'all' | 'unassigned' | keyof typeof SHOP_SECTION_LABELS;

export default function AdminProductsPage() {
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('');
  const [sectionFilter, setSectionFilter] = useState<SectionFilter>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [categories, setCategories] = useState<Array<{ id: number; name: string; parent?: number | null }>>([]);

  // Selection + bulk actions
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [moveCategoryId, setMoveCategoryId] = useState<string>('');
  const [bulkBusy, setBulkBusy] = useState(false);

  // Delete preview (dry run) → confirm
  const [deleteIds, setDeleteIds] = useState<number[] | null>(null);
  const [preview, setPreview] = useState<ProductBulkDeleteResult | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [deleteLoading, setDeleteLoading] = useState(false);

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 25;

  const filteredProducts = useMemo(() => products.filter(product => {
    const q = searchTerm.toLowerCase();
    const matchesSearch =
      product?.name?.toLowerCase().includes(q) ||
      product?.sku?.toLowerCase().includes(q);

    const matchesCategory = !categoryFilter || product?.category?.id === Number(categoryFilter);
    const matchesSection =
      sectionFilter === 'all' ||
      (sectionFilter === 'unassigned' ? !product.section : product.section === sectionFilter);
    const matchesStatus =
      statusFilter === 'all' ||
      (statusFilter === 'active' && product?.is_active) ||
      (statusFilter === 'inactive' && !product?.is_active);

    return matchesSearch && matchesCategory && matchesSection && matchesStatus;
  }), [products, searchTerm, categoryFilter, sectionFilter, statusFilter]);

  const totalPages = Math.ceil(filteredProducts.length / itemsPerPage);
  const paginatedProducts = filteredProducts.slice(
    (currentPage - 1) * itemsPerPage,
    currentPage * itemsPerPage
  );

  const pageIds = paginatedProducts.map(p => p.id);
  const allOnPageSelected = pageIds.length > 0 && pageIds.every(id => selected.has(id));
  const selectedIds = Array.from(selected);

  const fetchProducts = async () => {
    setLoading(true);
    setError(null);
    try {
      let url: string | null = '/crm-api/products/products/?ordering=-id';
      const all: Product[] = [];

      while (url) {
        const resp = await apiClient.get<PaginatedResponse<Product> | Product[]>(url);
        const pageItems = Array.isArray(resp.data) ? resp.data : resp.data.results || [];
        all.push(...pageItems);
        url = toRelative(Array.isArray(resp.data) ? null : (resp.data as PaginatedResponse<Product>).next);
      }

      setProducts(all);
      setSelected(new Set());
      setCurrentPage(1);
    } catch (e) {
      setError(extractErrorMessage(e, 'Failed to load products'));
    } finally {
      setLoading(false);
    }
  };

  const fetchCategories = async () => {
    try {
      let url: string | null = '/crm-api/products/categories/?ordering=name';
      const all: Array<{ id: number; name: string; parent?: number | null }> = [];
      while (url) {
        const resp = await apiClient.get<PaginatedResponse<{ id: number; name: string; parent?: number | null }>>(url);
        const items = Array.isArray(resp.data) ? resp.data : resp.data.results || [];
        all.push(...items);
        url = toRelative(Array.isArray(resp.data) ? null : resp.data.next);
      }
      setCategories(all.sort((a, b) => a.name.localeCompare(b.name)));
    } catch (e) {
      console.error('Failed to load categories:', e);
    }
  };

  useEffect(() => {
    fetchProducts();
    fetchCategories();
  }, []);

  const resetPage = () => setCurrentPage(1);

  const toggleOne = (id: number) => {
    setSelected(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const togglePage = () => {
    setSelected(prev => {
      const next = new Set(prev);
      if (allOnPageSelected) pageIds.forEach(id => next.delete(id));
      else pageIds.forEach(id => next.add(id));
      return next;
    });
  };

  const selectAllMatching = () => setSelected(new Set(filteredProducts.map(p => p.id)));

  // ── Delete: always preview first (server dry run), then confirm ──
  const openDeletePreview = async (ids: number[]) => {
    if (ids.length === 0) return;
    setDeleteIds(ids);
    setPreview(null);
    setPreviewLoading(true);
    setError(null);
    try {
      setPreview(await bulkDeleteProducts(ids, true));
    } catch (e) {
      setDeleteIds(null);
      setError(extractErrorMessage(e, 'Could not prepare delete'));
    } finally {
      setPreviewLoading(false);
    }
  };

  const closeDeleteDialog = () => {
    if (deleteLoading) return;
    setDeleteIds(null);
    setPreview(null);
  };

  const confirmDelete = async () => {
    if (!deleteIds) return;
    setDeleteLoading(true);
    try {
      const result = await bulkDeleteProducts(deleteIds, false);
      const deleted = new Set(result.deleted);
      const archived = new Set(result.archived.map(a => a.id));
      setProducts(prev => prev
        .filter(p => !deleted.has(p.id))
        .map(p => (archived.has(p.id) ? { ...p, is_active: false, published: false } : p)));
      setSelected(prev => new Set(Array.from(prev).filter(id => !deleted.has(id) && !archived.has(id))));
      const parts = [`${result.deleted.length} deleted`];
      if (result.archived.length) parts.push(`${result.archived.length} archived (have order/stock history)`);
      if (result.blocked.length) parts.push(`${result.blocked.length} could not be removed`);
      setNotice(parts.join(' · '));
      setDeleteIds(null);
      setPreview(null);
    } catch (e) {
      setError(extractErrorMessage(e, 'Bulk delete failed — some items may have been removed; reloading list'));
      setDeleteIds(null);
      setPreview(null);
      fetchProducts();
    } finally {
      setDeleteLoading(false);
    }
  };

  // ── Bulk update: move category / publish / unpublish ──
  const runBulkUpdate = async (changes: ProductBulkChanges, label: string) => {
    if (selectedIds.length === 0) return;
    setBulkBusy(true);
    setError(null);
    try {
      const updated = await bulkUpdateProducts(selectedIds, changes);
      setNotice(`${updated} product(s) ${label}.`);
      // Re-fetch so derived fields (category, section) come back from the server.
      await fetchProducts();
    } catch (e) {
      setError(extractErrorMessage(e, 'Bulk update failed'));
    } finally {
      setBulkBusy(false);
    }
  };

  const moveToCategory = () => {
    if (!moveCategoryId) return;
    const cat = categories.find(c => c.id === Number(moveCategoryId));
    runBulkUpdate({ category_id: Number(moveCategoryId) }, `moved to "${cat?.name ?? 'category'}"`);
  };

  const exportToPDF = () => {
    const doc = new jsPDF();
    const tableData = filteredProducts.map(product => [
      product?.name || 'N/A',
      product?.sku || 'N/A',
      product?.category?.name || 'N/A',
      product?.section ? SHOP_SECTION_LABELS[product.section] ?? product.section : '—',
      `$${product?.price || '0'}`,
      product?.is_active ? 'Active' : 'Inactive',
    ]);

    autoTable(doc, {
      head: [['Product Name', 'SKU', 'Category', 'Section', 'Price', 'Status']],
      body: tableData,
      styles: { fontSize: 9 },
      columnStyles: { 0: { cellWidth: 50 }, 1: { cellWidth: 28 } },
    });

    doc.save(`products-${format(new Date(), 'yyyy-MM-dd')}.pdf`);
  };

  const hasFilters = searchTerm || categoryFilter || sectionFilter !== 'all' || statusFilter !== 'all';

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Package className="w-6 h-6" />
          Products
        </h1>
        <div className="flex gap-2 w-full sm:w-auto">
          <Link href="/admin/products/create" className="flex-1 sm:flex-none">
            <Button className="w-full sm:w-auto">
              <Plus className="w-4 h-4 mr-2" />
              Create Product
            </Button>
          </Link>
          <Button onClick={exportToPDF} variant="outline" disabled={filteredProducts.length === 0}>
            <Download className="w-4 h-4 mr-2" />
            Export PDF
          </Button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-50 border border-red-200 flex items-center gap-3">
          <AlertCircle className="w-5 h-5 text-red-600 shrink-0" />
          <span className="text-red-700 flex-1">{error}</span>
          <button onClick={() => setError(null)} aria-label="Dismiss"><X className="w-4 h-4 text-red-500" /></button>
        </div>
      )}
      {notice && (
        <div className="p-4 rounded-lg bg-green-50 border border-green-200 flex items-center gap-3">
          <CheckCircle2 className="w-5 h-5 text-green-600 shrink-0" />
          <span className="text-green-800 flex-1">{notice}</span>
          <button onClick={() => setNotice(null)} aria-label="Dismiss"><X className="w-4 h-4 text-green-600" /></button>
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            <span>Filters</span>
            {hasFilters && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSearchTerm('');
                  setCategoryFilter('');
                  setSectionFilter('all');
                  setStatusFilter('all');
                  resetPage();
                }}
              >
                <X className="w-4 h-4 mr-2" />
                Clear Filters
              </Button>
            )}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div>
              <label className="text-sm font-medium mb-2 block">Search</label>
              <Input
                placeholder="Product name or SKU..."
                value={searchTerm}
                onChange={e => { setSearchTerm(e.target.value); resetPage(); }}
              />
            </div>
            <div>
              <label className="text-sm font-medium mb-2 block">Shop Section</label>
              <select
                value={sectionFilter}
                onChange={e => { setSectionFilter(e.target.value as SectionFilter); resetPage(); }}
                className="w-full border rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500"
              >
                <option value="all">All Sections</option>
                {Object.entries(SHOP_SECTION_LABELS).map(([key, label]) => (
                  <option key={key} value={key}>{label}</option>
                ))}
                <option value="unassigned">Not in a section</option>
              </select>
            </div>
            <div>
              <label className="text-sm font-medium mb-2 block">Category</label>
              <select
                value={categoryFilter}
                onChange={e => { setCategoryFilter(e.target.value); resetPage(); }}
                className="w-full border rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500"
              >
                <option value="">All Categories</option>
                {(categories || []).map(cat => (
                  <option key={cat?.id} value={cat?.id}>
                    {cat?.name || 'N/A'}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-sm font-medium mb-2 block">Status</label>
              <select
                value={statusFilter}
                onChange={e => { setStatusFilter(e.target.value as 'all' | 'active' | 'inactive'); resetPage(); }}
                className="w-full border rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500"
              >
                <option value="all">All</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Bulk action bar */}
      {selected.size > 0 && (
        <div className="sticky top-2 z-20 p-3 rounded-lg border border-blue-200 bg-blue-50 shadow-sm flex flex-col lg:flex-row lg:items-center gap-3">
          <div className="text-sm font-medium text-blue-900 flex items-center gap-3 flex-wrap">
            <span>{selected.size} selected</span>
            {selected.size < filteredProducts.length && (
              <button className="underline text-blue-700" onClick={selectAllMatching}>
                Select all {filteredProducts.length} matching
              </button>
            )}
            <button className="underline text-blue-700" onClick={() => setSelected(new Set())}>Clear</button>
          </div>
          <div className="flex flex-wrap items-center gap-2 lg:ml-auto">
            <select
              value={moveCategoryId}
              onChange={e => setMoveCategoryId(e.target.value)}
              className="border rounded-lg px-2 py-1.5 text-sm bg-white"
              aria-label="Move selected to category"
            >
              <option value="">Move to category…</option>
              {categories.map(cat => (
                <option key={cat.id} value={cat.id}>{cat.name}</option>
              ))}
            </select>
            <Button size="sm" variant="outline" onClick={moveToCategory} disabled={!moveCategoryId || bulkBusy}>
              <FolderInput className="w-4 h-4 mr-1" /> Move
            </Button>
            <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => runBulkUpdate({ published: true }, 'published to the shop')}>
              <Eye className="w-4 h-4 mr-1" /> Publish
            </Button>
            <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => runBulkUpdate({ published: false }, 'hidden from the shop')}>
              <EyeOff className="w-4 h-4 mr-1" /> Unpublish
            </Button>
            <Button size="sm" variant="destructive" disabled={bulkBusy} onClick={() => openDeletePreview(selectedIds)}>
              <Trash2 className="w-4 h-4 mr-1" /> Delete {selected.size}
            </Button>
          </div>
        </div>
      )}

      <LocalErrorBoundary>
        <Card>
          <CardHeader>
            <CardTitle>Products ({filteredProducts.length})</CardTitle>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="text-center py-8 text-gray-500">Loading products...</div>
            ) : paginatedProducts.length === 0 ? (
              <div className="text-center py-8 text-gray-500">No products found</div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="border-b">
                      <tr>
                        <th className="py-2 px-3 w-8">
                          <input
                            type="checkbox"
                            className="w-4 h-4"
                            checked={allOnPageSelected}
                            onChange={togglePage}
                            aria-label="Select all on this page"
                          />
                        </th>
                        <th className="text-left py-2 px-3">Product</th>
                        <th className="text-left py-2 px-3">SKU</th>
                        <th className="text-left py-2 px-3">Category</th>
                        <th className="text-left py-2 px-3">Section</th>
                        <th className="text-left py-2 px-3">Price</th>
                        <th className="text-left py-2 px-3">Status</th>
                        <th className="text-left py-2 px-3">Shop</th>
                        <th className="text-left py-2 px-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(paginatedProducts || []).map(product => (
                        <tr
                          key={product?.id}
                          className={`border-b hover:bg-gray-50 ${selected.has(product.id) ? 'bg-blue-50/60' : ''}`}
                        >
                          <td className="py-3 px-3">
                            <input
                              type="checkbox"
                              className="w-4 h-4"
                              checked={selected.has(product.id)}
                              onChange={() => toggleOne(product.id)}
                              aria-label={`Select ${product.name}`}
                            />
                          </td>
                          <td className="py-3 px-3 font-medium">{product?.name || 'N/A'}</td>
                          <td className="py-3 px-3 font-mono text-xs">{product?.sku || 'N/A'}</td>
                          <td className="py-3 px-3 text-xs">{product?.category?.name || 'N/A'}</td>
                          <td className="py-3 px-3 text-xs">
                            {product.section ? (
                              <span className="inline-flex px-2 py-0.5 rounded-full bg-blue-50 text-blue-800 border border-blue-200">
                                {SHOP_SECTION_LABELS[product.section] ?? product.section}
                              </span>
                            ) : (
                              <span className="text-gray-400" title="Not under a section category — the shop places it by keywords">—</span>
                            )}
                          </td>
                          <td className="py-3 px-3">${product?.price || '0'}</td>
                          <td className="py-3 px-3">
                            <span
                              className={`inline-flex items-center px-2 py-1 rounded-full text-xs font-medium ${
                                product?.is_active
                                  ? 'bg-green-100 text-green-800'
                                  : 'bg-red-100 text-red-800'
                              }`}
                            >
                              {product?.is_active ? 'Active' : 'Inactive'}
                            </span>
                          </td>
                          <td className="py-3 px-3">
                            <span
                              className={`inline-flex items-center px-2 py-1 rounded-full text-xs font-medium ${
                                product?.published
                                  ? 'bg-indigo-100 text-indigo-800'
                                  : 'bg-gray-100 text-gray-600'
                              }`}
                            >
                              {product?.published ? 'Published' : 'Hidden'}
                            </span>
                          </td>
                          <td className="py-3 px-3">
                            <div className="flex gap-2">
                              <Link href={`/admin/products/${product?.id}`}>
                                <Button variant="outline" size="sm" aria-label="Edit">
                                  <Edit2 className="w-4 h-4" />
                                </Button>
                              </Link>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => openDeletePreview([product.id])}
                                className="text-red-600 hover:bg-red-50"
                                aria-label="Delete"
                              >
                                <Trash2 className="w-4 h-4" />
                              </Button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {totalPages > 1 && (
                  <div className="mt-4 flex items-center justify-between">
                    <span className="text-xs text-gray-500">
                      Showing {(currentPage - 1) * itemsPerPage + 1}-{Math.min(currentPage * itemsPerPage, filteredProducts.length)} of {filteredProducts.length}
                    </span>
                    <div className="flex gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                        disabled={currentPage === 1}
                      >
                        Previous
                      </Button>
                      <span className="flex items-center px-3 text-sm">
                        Page {currentPage} of {totalPages}
                      </span>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                        disabled={currentPage === totalPages}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>
      </LocalErrorBoundary>

      {/* Delete preview / confirmation */}
      <Dialog open={deleteIds !== null} onOpenChange={open => { if (!open) closeDeleteDialog(); }}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>
              Delete {deleteIds?.length ?? 0} product{deleteIds?.length === 1 ? '' : 's'}?
            </DialogTitle>
          </DialogHeader>

          {previewLoading || !preview ? (
            <p className="text-sm text-gray-500 py-4">Checking what can be deleted…</p>
          ) : (
            <div className="space-y-3 text-sm">
              <p>
                <strong>{preview.deleted.length}</strong> will be <strong>permanently deleted</strong>.
              </p>

              {preview.archived.length > 0 && (
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-200">
                  <p className="text-amber-900">
                    <strong>{preview.archived.length}</strong> have order or stock history and will be{' '}
                    <strong>archived</strong> instead (hidden from the shop and WhatsApp catalogue; past orders stay intact):
                  </p>
                  <ul className="mt-2 max-h-32 overflow-y-auto list-disc pl-5 text-xs text-amber-900">
                    {preview.archived.map(a => (
                      <li key={a.id}>{a.name} <span className="text-amber-700">— {a.reason}</span></li>
                    ))}
                  </ul>
                </div>
              )}

              {(preview.side_effects.removed_from_solar_packages.length > 0 ||
                preview.side_effects.warranty_rules_deleted > 0 ||
                preview.side_effects.modules_deleted.length > 0) && (
                <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-900">
                  <p className="font-semibold mb-1">This will also:</p>
                  <ul className="list-disc pl-5 text-xs space-y-1">
                    {preview.side_effects.removed_from_solar_packages.length > 0 && (
                      <li>Remove them from solar package(s): {preview.side_effects.removed_from_solar_packages.join(', ')}</li>
                    )}
                    {preview.side_effects.warranty_rules_deleted > 0 && (
                      <li>Delete {preview.side_effects.warranty_rules_deleted} product warranty rule(s)</li>
                    )}
                    {preview.side_effects.modules_deleted.length > 0 && (
                      <li>Delete linked module(s): {preview.side_effects.modules_deleted.join(', ')}</li>
                    )}
                  </ul>
                </div>
              )}

              {preview.not_found.length > 0 && (
                <p className="text-xs text-gray-500">{preview.not_found.length} no longer exist and will be skipped.</p>
              )}
              <p className="text-xs text-gray-500">Deleting cannot be undone.</p>
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={closeDeleteDialog} disabled={deleteLoading}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={confirmDelete}
              disabled={deleteLoading || previewLoading || !preview}
            >
              {deleteLoading ? 'Working…' : 'Confirm'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
