'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  FiMessageCircle, FiSave, FiUpload, FiAlertCircle, FiCheckCircle, FiX, FiRefreshCw, FiGlobe, FiMail, FiMapPin,
} from 'react-icons/fi';
import apiClient from '@/app/lib/apiClient';
import { extractErrorMessage } from '@/app/lib/apiUtils';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

interface Profile {
  about: string | null;
  address: string | null;
  description: string | null;
  email: string | null;
  profile_picture_url: string | null;
  websites: string[] | null;
  vertical: string | null;
}

interface ProfileResponse {
  profile: Profile;
  phone_number_id: string;
  config_name: string;
  verified_name: string | null;
  display_phone_number: string | null;
  verticals: { value: string; label: string }[];
  limits: { about: number; address: number; description: number; email: number; websites: number };
}

interface FormState {
  about: string;
  description: string;
  address: string;
  email: string;
  website1: string;
  website2: string;
  vertical: string;
}

const PHOTO_MAX_BYTES = 5 * 1024 * 1024;
const PHOTO_MIN_SIDE = 192;

const toForm = (p: Profile): FormState => ({
  about: p.about ?? '',
  description: p.description ?? '',
  address: p.address ?? '',
  email: p.email ?? '',
  website1: p.websites?.[0] ?? '',
  website2: p.websites?.[1] ?? '',
  vertical: p.vertical ?? 'UNDEFINED',
});

function Counter({ value, max }: { value: string; max: number }) {
  const over = value.length > max;
  return (
    <span className={`text-xs ${over ? 'text-red-600 font-semibold' : 'text-gray-400'}`}>
      {value.length}/{max}
    </span>
  );
}

function readImageSize(file: File): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { resolve({ width: img.naturalWidth, height: img.naturalHeight }); URL.revokeObjectURL(url); };
    img.onerror = () => { reject(new Error('unreadable')); URL.revokeObjectURL(url); };
    img.src = url;
  });
}

export default function WhatsAppProfilePage() {
  const [data, setData] = useState<ProfileResponse | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<string | null>(null);

  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<ProfileResponse>('/crm-api/meta/api/business-profile/');
      setData(res.data);
      setForm(toForm(res.data.profile));
      setFieldErrors({});
    } catch (e) {
      setError(extractErrorMessage(e, 'Could not load the WhatsApp profile.'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);
  useEffect(() => () => { if (photoPreview) URL.revokeObjectURL(photoPreview); }, [photoPreview]);

  // Only send fields that actually changed: a PATCH with unchanged values still
  // counts against Meta's rate limits and can trip re-validation of old data.
  const changes = useMemo(() => {
    if (!data || !form) return {};
    const original = toForm(data.profile);
    const out: Record<string, unknown> = {};
    (['about', 'description', 'address', 'email', 'vertical'] as const).forEach((k) => {
      if (form[k].trim() !== original[k].trim()) out[k] = form[k].trim();
    });
    if (form.website1.trim() !== original.website1.trim() || form.website2.trim() !== original.website2.trim()) {
      out.websites = [form.website1, form.website2].map((w) => w.trim()).filter(Boolean);
    }
    return out;
  }, [data, form]);
  const dirty = Object.keys(changes).length > 0;

  const limits = data?.limits;
  const overLimit = !!(form && limits && (
    form.about.length > limits.about || form.description.length > limits.description ||
    form.address.length > limits.address || form.email.length > limits.email
  ));

  const set = (k: keyof FormState) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    setForm((f) => (f ? { ...f, [k]: e.target.value } : f));
    setFieldErrors((fe) => {
      const key = k.startsWith('website') ? 'websites' : k;
      if (!fe[key]) return fe;
      const next = { ...fe };
      delete next[key];
      return next;
    });
  };

  const save = async () => {
    if (!dirty) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.patch<ProfileResponse>('/crm-api/meta/api/business-profile/', changes);
      setData(res.data);
      setForm(toForm(res.data.profile));
      setFieldErrors({});
      setNotice('Profile updated. Customers may take a few minutes to see the change.');
    } catch (e: unknown) {
      const fe = (e as { response?: { data?: { field_errors?: Record<string, string> } } })?.response?.data?.field_errors;
      if (fe) setFieldErrors(fe);
      setError(extractErrorMessage(e, 'Could not update the profile.'));
    } finally {
      setSaving(false);
    }
  };

  const onPickPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    setPhotoError(null);
    if (!file) return;
    if (!['image/jpeg', 'image/png'].includes(file.type)) return setPhotoError('Use a JPEG or PNG image.');
    if (file.size > PHOTO_MAX_BYTES) return setPhotoError('The image must be 5 MB or smaller.');
    try {
      const { width, height } = await readImageSize(file);
      if (Math.min(width, height) < PHOTO_MIN_SIDE) {
        return setPhotoError(`Too small (${width}×${height}). Use at least ${PHOTO_MIN_SIDE}×${PHOTO_MIN_SIDE}; 640×640 is ideal.`);
      }
      if (width !== height) {
        setPhotoError(`Not square (${width}×${height}): WhatsApp will crop it to a circle. A square image looks best.`);
      }
    } catch {
      return setPhotoError('That file could not be read as an image.');
    }
    setPhotoFile(file);
    setPhotoPreview(URL.createObjectURL(file));
  };

  const uploadPhoto = async () => {
    if (!photoFile) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const body = new FormData();
      body.append('photo', photoFile);
      // The shared client defaults to a JSON Content-Type, which makes axios
      // serialise FormData as JSON. Declaring multipart keeps the FormData, and
      // axios then drops the header so the browser adds the boundary itself.
      const res = await apiClient.post<{ profile: Profile }>('/crm-api/meta/api/business-profile/photo/', body, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setData((d) => (d ? { ...d, profile: res.data.profile } : d));
      setPhotoFile(null);
      setPhotoPreview(null);
      setPhotoError(null);
      setNotice('Profile photo updated.');
    } catch (e) {
      setError(extractErrorMessage(e, 'Could not upload the photo.'));
    } finally {
      setUploading(false);
    }
  };

  const verticalLabel = data?.verticals.find((v) => v.value === form?.vertical)?.label;
  const shownPhoto = photoPreview || data?.profile.profile_picture_url || null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <FiMessageCircle className="w-6 h-6" /> WhatsApp Profile
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            What customers see when they tap your business in WhatsApp.
            {data && <> {data.display_phone_number || `Number ID ${data.phone_number_id}`} ({data.config_name}).</>}
          </p>
        </div>
        <Button variant="outline" onClick={load} disabled={loading || saving}>
          <FiRefreshCw className={`mr-2 ${loading ? 'animate-spin' : ''}`} /> Reload from WhatsApp
        </Button>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-50 border border-red-200 flex items-center gap-3">
          <FiAlertCircle className="w-5 h-5 text-red-600 shrink-0" />
          <span className="text-red-700 flex-1">{error}</span>
          <button onClick={() => setError(null)} aria-label="Dismiss"><FiX className="text-red-500" /></button>
        </div>
      )}
      {notice && (
        <div className="p-4 rounded-lg bg-green-50 border border-green-200 flex items-center gap-3">
          <FiCheckCircle className="w-5 h-5 text-green-600 shrink-0" />
          <span className="text-green-800 flex-1">{notice}</span>
          <button onClick={() => setNotice(null)} aria-label="Dismiss"><FiX className="text-green-600" /></button>
        </div>
      )}

      {loading && !form ? (
        <p className="text-gray-500">Loading profile from WhatsApp…</p>
      ) : form && data && limits ? (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          <div className="xl:col-span-2 space-y-6">
            <Card>
              <CardHeader>
                <CardTitle>Profile photo</CardTitle>
                <CardDescription>JPEG or PNG, at least 192×192 (640×640 recommended), up to 5 MB.</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col sm:flex-row items-start sm:items-center gap-4">
                <div className="w-24 h-24 rounded-full overflow-hidden bg-gray-100 border flex items-center justify-center shrink-0">
                  {shownPhoto
                    // eslint-disable-next-line @next/next/no-img-element
                    ? <img src={shownPhoto} alt="WhatsApp profile" className="w-full h-full object-cover" />
                    : <FiMessageCircle className="w-8 h-8 text-gray-400" />}
                </div>
                <div className="space-y-2">
                  <input ref={fileInput} type="file" accept="image/jpeg,image/png" className="hidden" onChange={onPickPhoto} />
                  <div className="flex gap-2 flex-wrap">
                    <Button variant="outline" onClick={() => fileInput.current?.click()} disabled={uploading}>
                      Choose image
                    </Button>
                    {photoFile && (
                      <>
                        <Button onClick={uploadPhoto} disabled={uploading}>
                          <FiUpload className="mr-2" /> {uploading ? 'Uploading…' : 'Upload to WhatsApp'}
                        </Button>
                        <Button variant="ghost" disabled={uploading} onClick={() => { setPhotoFile(null); setPhotoPreview(null); setPhotoError(null); }}>
                          Cancel
                        </Button>
                      </>
                    )}
                  </div>
                  {photoError && <p className={`text-xs ${photoFile ? 'text-amber-700' : 'text-red-600'}`}>{photoError}</p>}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Business details</CardTitle>
                <CardDescription>
                  The display name can&apos;t be changed here: WhatsApp reviews name changes in WhatsApp Manager.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-5">
                <div>
                  <div className="flex justify-between items-center mb-1">
                    <Label htmlFor="about">About <span className="text-red-500">*</span></Label>
                    <Counter value={form.about} max={limits.about} />
                  </div>
                  <Input id="about" value={form.about} onChange={set('about')} placeholder="e.g. Solar, appliances & phones — delivered nationwide" />
                  <p className="text-xs text-gray-500 mt-1">Short status line shown under your name.</p>
                  {fieldErrors.about && <p className="text-xs text-red-600 mt-1">{fieldErrors.about}</p>}
                </div>

                <div>
                  <div className="flex justify-between items-center mb-1">
                    <Label htmlFor="description">Description</Label>
                    <Counter value={form.description} max={limits.description} />
                  </div>
                  <Textarea id="description" rows={4} value={form.description} onChange={set('description')}
                    placeholder="What you sell, where you deliver, opening hours…" />
                  {fieldErrors.description && <p className="text-xs text-red-600 mt-1">{fieldErrors.description}</p>}
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <div className="flex justify-between items-center mb-1">
                      <Label htmlFor="vertical">Category</Label>
                    </div>
                    <select id="vertical" value={form.vertical} onChange={set('vertical')}
                      className="w-full border rounded-md px-3 py-2 text-sm bg-white">
                      {data.verticals.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
                    </select>
                    {fieldErrors.vertical && <p className="text-xs text-red-600 mt-1">{fieldErrors.vertical}</p>}
                  </div>
                  <div>
                    <div className="flex justify-between items-center mb-1">
                      <Label htmlFor="email">Email</Label>
                      <Counter value={form.email} max={limits.email} />
                    </div>
                    <Input id="email" type="email" value={form.email} onChange={set('email')} placeholder="sales@example.com" />
                    {fieldErrors.email && <p className="text-xs text-red-600 mt-1">{fieldErrors.email}</p>}
                  </div>
                </div>

                <div>
                  <div className="flex justify-between items-center mb-1">
                    <Label htmlFor="address">Address</Label>
                    <Counter value={form.address} max={limits.address} />
                  </div>
                  <Input id="address" value={form.address} onChange={set('address')} placeholder="Street, city" />
                  {fieldErrors.address && <p className="text-xs text-red-600 mt-1">{fieldErrors.address}</p>}
                </div>

                <div>
                  <Label className="mb-1 block">Websites (up to {limits.websites})</Label>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <Input value={form.website1} onChange={set('website1')} placeholder="https://hanna.co.zw/shop" />
                    <Input value={form.website2} onChange={set('website2')} placeholder="https://…" />
                  </div>
                  {fieldErrors.websites && <p className="text-xs text-red-600 mt-1">{fieldErrors.websites}</p>}
                </div>

                <div className="flex items-center gap-3 pt-2">
                  <Button onClick={save} disabled={!dirty || saving || overLimit}>
                    <FiSave className="mr-2" /> {saving ? 'Saving…' : 'Save to WhatsApp'}
                  </Button>
                  {dirty && !saving && (
                    <Button variant="ghost" onClick={() => { setForm(toForm(data.profile)); setFieldErrors({}); }}>
                      Discard changes
                    </Button>
                  )}
                  {!dirty && <span className="text-xs text-gray-400">No unsaved changes</span>}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Preview */}
          <Card className="h-fit xl:sticky xl:top-4">
            <CardHeader>
              <CardTitle>Preview</CardTitle>
              <CardDescription>Roughly how the profile appears in WhatsApp.</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="rounded-2xl border bg-[#f0f2f5] overflow-hidden">
                <div className="bg-white flex flex-col items-center px-4 pt-6 pb-4">
                  <div className="w-24 h-24 rounded-full overflow-hidden bg-gray-200 flex items-center justify-center">
                    {shownPhoto
                      // eslint-disable-next-line @next/next/no-img-element
                      ? <img src={shownPhoto} alt="" className="w-full h-full object-cover" />
                      : <FiMessageCircle className="w-8 h-8 text-gray-400" />}
                  </div>
                  <p className="mt-3 font-semibold text-gray-900">{data.verified_name || data.config_name}</p>
                  {data.display_phone_number && <p className="text-xs text-gray-500">{data.display_phone_number}</p>}
                  {verticalLabel && form.vertical !== 'UNDEFINED' && <p className="text-xs text-gray-500">{verticalLabel}</p>}
                </div>
                <div className="bg-white mt-2 px-4 py-3 text-sm text-gray-800 whitespace-pre-wrap">
                  {form.about || <span className="text-gray-400">About text</span>}
                </div>
                {(form.description || form.address || form.email || form.website1 || form.website2) && (
                  <div className="bg-white mt-2 px-4 py-3 space-y-2 text-sm text-gray-700">
                    {form.description && <p className="whitespace-pre-wrap">{form.description}</p>}
                    {form.address && <p className="flex gap-2"><FiMapPin className="mt-0.5 shrink-0" />{form.address}</p>}
                    {form.email && <p className="flex gap-2"><FiMail className="mt-0.5 shrink-0" />{form.email}</p>}
                    {[form.website1, form.website2].filter(Boolean).map((w) => (
                      <p key={w} className="flex gap-2 text-[#027eb5] break-all"><FiGlobe className="mt-0.5 shrink-0" />{w}</p>
                    ))}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
