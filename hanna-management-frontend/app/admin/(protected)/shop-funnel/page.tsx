'use client';

/** Online shop funnel from first-party data: carts → orders → paid. */
import { useEffect, useState } from 'react';
import apiClient from '@/app/lib/apiClient';
import { extractErrorMessage } from '@/app/lib/apiUtils';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

interface Funnel {
  days: number;
  totals: {
    carts: number;
    orders: number;
    paid: number;
    expired: number;
    revenue: string;
    needs_attention: number;
    cart_to_order: number | null;
    order_to_paid: number | null;
  };
  daily: { date: string; carts: number; orders: number; paid: number; expired: number; revenue: string }[];
}

const RANGES = [7, 30, 90];
const usd = (v: string | number) => `$${Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default function ShopFunnelPage() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Funnel | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .get<Funnel>('/crm-api/shop/admin/funnel/', { params: { days } })
      .then((r) => !cancelled && (setData(r.data), setError(null)))
      .catch((err) => !cancelled && setError(extractErrorMessage(err, 'Could not load the funnel.')));
    return () => {
      cancelled = true;
    };
  }, [days]);

  const t = data?.totals;
  const steps = t
    ? [
        { label: 'Carts started', value: t.carts, rate: null as number | null },
        { label: 'Orders placed', value: t.orders, rate: t.cart_to_order },
        { label: 'Orders paid', value: t.paid, rate: t.order_to_paid },
      ]
    : [];

  return (
    <div className="space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Online shop funnel</h1>
          <p className="text-sm text-gray-500">Web shop orders only. Revenue counts paid orders.</p>
        </div>
        <div className="inline-flex rounded-md border" role="group" aria-label="Date range">
          {RANGES.map((r) => (
            <button
              key={r}
              onClick={() => setDays(r)}
              aria-pressed={days === r}
              className={`px-3 py-1.5 text-sm ${days === r ? 'bg-gray-900 text-white' : 'hover:bg-gray-50'}`}
            >
              {r} days
            </button>
          ))}
        </div>
      </div>
      {error && <p className="rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {t && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {steps.map((s) => (
              <Card key={s.label}>
                <CardHeader className="pb-1">
                  <CardTitle className="text-sm font-medium text-gray-500">{s.label}</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-3xl font-bold tabular-nums">{s.value.toLocaleString()}</p>
                  {s.rate !== null && <p className="text-sm text-gray-500">{s.rate}% of previous step</p>}
                </CardContent>
              </Card>
            ))}
            <Card>
              <CardHeader className="pb-1">
                <CardTitle className="text-sm font-medium text-gray-500">Revenue</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-bold tabular-nums">{usd(t.revenue)}</p>
                <p className="text-sm text-gray-500">
                  {t.expired} expired unpaid{t.needs_attention ? ` · ${t.needs_attention} need attention` : ''}
                </p>
              </CardContent>
            </Card>
          </div>
          {t.needs_attention > 0 && (
            <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              {t.needs_attention} paid order(s) could not re-reserve stock after their hold expired. Check them under Orders (attention reason).
            </p>
          )}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">By day</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {data.daily.length === 0 ? (
                <p className="text-sm text-gray-500">No shop activity in this period.</p>
              ) : (
                <table className="w-full text-sm tabular-nums">
                  <thead className="text-left text-gray-500">
                    <tr>
                      <th className="py-2">Date</th>
                      <th className="text-right">Carts</th>
                      <th className="text-right">Orders</th>
                      <th className="text-right">Paid</th>
                      <th className="text-right">Expired</th>
                      <th className="text-right">Revenue</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {[...data.daily].reverse().map((d) => (
                      <tr key={d.date}>
                        <td className="py-2">{d.date}</td>
                        <td className="text-right">{d.carts}</td>
                        <td className="text-right">{d.orders}</td>
                        <td className="text-right">{d.paid}</td>
                        <td className="text-right">{d.expired}</td>
                        <td className="text-right">{usd(d.revenue)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
