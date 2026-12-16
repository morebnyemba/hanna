'use client';

/**
 * Delivery zones and collection points for the online shop checkout.
 * With no active zones, checkout still takes delivery orders and shows
 * "fee to be confirmed"; with no collection points, collection is hidden.
 */
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { FiEdit2, FiMapPin, FiPlus, FiTrash2, FiTruck, FiX } from 'react-icons/fi';
import apiClient from '@/app/lib/apiClient';
import { extractErrorMessage } from '@/app/lib/apiUtils';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

type Kind = 'zones' | 'pickups';

interface Zone {
  id?: number;
  name: string;
  description: string;
  fee: string;
  free_over: string | null;
  estimated_days: string;
  is_active: boolean;
  sort_order: number;
}

interface Pickup {
  id?: number;
  name: string;
  address: string;
  opening_hours: string;
  phone: string;
  is_active: boolean;
  sort_order: number;
}

const ENDPOINT: Record<Kind, string> = {
  zones: '/crm-api/shop/admin/delivery-zones/',
  pickups: '/crm-api/shop/admin/pickup-locations/',
};

const EMPTY_ZONE: Zone = { name: '', description: '', fee: '0.00', free_over: null, estimated_days: '', is_active: true, sort_order: 0 };
const EMPTY_PICKUP: Pickup = { name: '', address: '', opening_hours: '', phone: '', is_active: true, sort_order: 0 };

export default function ShopDeliveryPage() {
  const [zones, setZones] = useState<Zone[]>([]);
  const [pickups, setPickups] = useState<Pickup[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ kind: 'zones'; item: Zone } | { kind: 'pickups'; item: Pickup } | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [z, p] = await Promise.all([apiClient.get<Zone[]>(ENDPOINT.zones), apiClient.get<Pickup[]>(ENDPOINT.pickups)]);
      setZones(z.data);
      setPickups(p.data);
      setError(null);
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not load delivery settings.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function save(ev: FormEvent) {
    ev.preventDefault();
    if (!editing) return;
    setSaving(true);
    try {
      const { kind, item } = editing;
      const body = kind === 'zones' ? { ...item, free_over: (item as Zone).free_over || null } : item;
      if (item.id) await apiClient.put(`${ENDPOINT[kind]}${item.id}/`, body);
      else await apiClient.post(ENDPOINT[kind], body);
      setEditing(null);
      await load();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not save.'));
    } finally {
      setSaving(false);
    }
  }

  async function remove(kind: Kind, id: number, name: string) {
    if (!confirm(`Delete "${name}"? Past orders keep their details. Consider deactivating instead.`)) return;
    try {
      await apiClient.delete(`${ENDPOINT[kind]}${id}/`);
      await load();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not delete.'));
    }
  }

  async function toggle(kind: Kind, item: Zone | Pickup) {
    try {
      await apiClient.patch(`${ENDPOINT[kind]}${item.id}/`, { is_active: !item.is_active });
      await load();
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not update.'));
    }
  }

  return (
    <div className="space-y-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-bold">Shop delivery &amp; collection</h1>
        <p className="text-sm text-gray-500">Options shown at online checkout. Changes apply immediately.</p>
      </div>
      {error && (
        <div className="flex items-center justify-between rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
          <button onClick={() => setError(null)} aria-label="Dismiss">
            <FiX />
          </button>
        </div>
      )}

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2">
              <FiTruck /> Delivery zones
            </CardTitle>
            <CardDescription>With no active zones, customers can still order delivery and the fee is confirmed later.</CardDescription>
          </div>
          <Button size="sm" onClick={() => setEditing({ kind: 'zones', item: { ...EMPTY_ZONE } })}>
            <FiPlus className="mr-1" /> Add zone
          </Button>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-sm text-gray-500">Loading…</p>
          ) : zones.length === 0 ? (
            <p className="text-sm text-gray-500">No zones yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-gray-500">
                  <tr>
                    <th className="py-2">Name</th>
                    <th>Fee</th>
                    <th>Free over</th>
                    <th>Estimate</th>
                    <th>Active</th>
                    <th className="sr-only">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {zones.map((z) => (
                    <tr key={z.id}>
                      <td className="py-2 font-medium">{z.name}</td>
                      <td>${z.fee}</td>
                      <td>{z.free_over ? `$${z.free_over}` : '—'}</td>
                      <td>{z.estimated_days || '—'}</td>
                      <td>
                        <input type="checkbox" checked={z.is_active} onChange={() => toggle('zones', z)} aria-label={`${z.name} active`} />
                      </td>
                      <td className="space-x-1 text-right">
                        <Button size="sm" variant="ghost" onClick={() => setEditing({ kind: 'zones', item: { ...z } })} aria-label={`Edit ${z.name}`}>
                          <FiEdit2 />
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => remove('zones', z.id!, z.name)} aria-label={`Delete ${z.name}`}>
                          <FiTrash2 className="text-red-600" />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2">
              <FiMapPin /> Collection points
            </CardTitle>
            <CardDescription>Collection is free. With no active points, the collection option is hidden.</CardDescription>
          </div>
          <Button size="sm" onClick={() => setEditing({ kind: 'pickups', item: { ...EMPTY_PICKUP } })}>
            <FiPlus className="mr-1" /> Add point
          </Button>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-sm text-gray-500">Loading…</p>
          ) : pickups.length === 0 ? (
            <p className="text-sm text-gray-500">No collection points yet.</p>
          ) : (
            <ul className="divide-y text-sm">
              {pickups.map((p) => (
                <li key={p.id} className="flex items-start justify-between gap-4 py-3">
                  <div>
                    <p className="font-medium">
                      {p.name} {!p.is_active && <span className="ml-1 rounded bg-gray-100 px-1.5 text-xs text-gray-500">inactive</span>}
                    </p>
                    <p className="whitespace-pre-line text-gray-500">{[p.address, p.opening_hours, p.phone].filter(Boolean).join('\n')}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <input type="checkbox" checked={p.is_active} onChange={() => toggle('pickups', p)} aria-label={`${p.name} active`} />
                    <Button size="sm" variant="ghost" onClick={() => setEditing({ kind: 'pickups', item: { ...p } })} aria-label={`Edit ${p.name}`}>
                      <FiEdit2 />
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => remove('pickups', p.id!, p.name)} aria-label={`Delete ${p.name}`}>
                      <FiTrash2 className="text-red-600" />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {editing && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-labelledby="edit-title">
          <form onSubmit={save} className="w-full max-w-lg space-y-4 rounded-lg bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 id="edit-title" className="text-lg font-semibold">
                {editing.item.id ? 'Edit' : 'Add'} {editing.kind === 'zones' ? 'delivery zone' : 'collection point'}
              </h2>
              <button type="button" onClick={() => setEditing(null)} aria-label="Close">
                <FiX />
              </button>
            </div>
            <div>
              <Label htmlFor="f-name">Name</Label>
              <Input
                id="f-name"
                required
                value={editing.item.name}
                onChange={(e) => setEditing({ ...editing, item: { ...editing.item, name: e.target.value } } as typeof editing)}
              />
            </div>
            {editing.kind === 'zones' ? (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <Label htmlFor="f-fee">Fee (USD)</Label>
                    <Input id="f-fee" type="number" min="0" step="0.01" required value={editing.item.fee}
                      onChange={(e) => setEditing({ kind: 'zones', item: { ...editing.item, fee: e.target.value } })} />
                  </div>
                  <div>
                    <Label htmlFor="f-free">Free over (USD, optional)</Label>
                    <Input id="f-free" type="number" min="0" step="0.01" value={editing.item.free_over ?? ''}
                      onChange={(e) => setEditing({ kind: 'zones', item: { ...editing.item, free_over: e.target.value || null } })} />
                  </div>
                </div>
                <div>
                  <Label htmlFor="f-est">Estimated delivery</Label>
                  <Input id="f-est" placeholder="1–2 days" value={editing.item.estimated_days}
                    onChange={(e) => setEditing({ kind: 'zones', item: { ...editing.item, estimated_days: e.target.value } })} />
                </div>
                <div>
                  <Label htmlFor="f-desc">Areas covered</Label>
                  <Textarea id="f-desc" placeholder="Harare CBD, Avondale, Borrowdale…" value={editing.item.description}
                    onChange={(e) => setEditing({ kind: 'zones', item: { ...editing.item, description: e.target.value } })} />
                </div>
              </>
            ) : (
              <>
                <div>
                  <Label htmlFor="f-addr">Address</Label>
                  <Textarea id="f-addr" required value={editing.item.address}
                    onChange={(e) => setEditing({ kind: 'pickups', item: { ...editing.item, address: e.target.value } })} />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <Label htmlFor="f-hours">Opening hours</Label>
                    <Input id="f-hours" placeholder="Mon–Fri 8–5, Sat 8–1" value={editing.item.opening_hours}
                      onChange={(e) => setEditing({ kind: 'pickups', item: { ...editing.item, opening_hours: e.target.value } })} />
                  </div>
                  <div>
                    <Label htmlFor="f-phone">Phone</Label>
                    <Input id="f-phone" value={editing.item.phone}
                      onChange={(e) => setEditing({ kind: 'pickups', item: { ...editing.item, phone: e.target.value } })} />
                  </div>
                </div>
              </>
            )}
            <div className="grid grid-cols-2 items-end gap-3">
              <div>
                <Label htmlFor="f-sort">Sort order</Label>
                <Input id="f-sort" type="number" value={editing.item.sort_order}
                  onChange={(e) => setEditing({ ...editing, item: { ...editing.item, sort_order: Number(e.target.value) || 0 } } as typeof editing)} />
              </div>
              <label className="flex h-10 items-center gap-2 text-sm">
                <input type="checkbox" checked={editing.item.is_active}
                  onChange={(e) => setEditing({ ...editing, item: { ...editing.item, is_active: e.target.checked } } as typeof editing)} />
                Active
              </label>
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={saving}>
                {saving ? 'Saving…' : 'Save'}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
