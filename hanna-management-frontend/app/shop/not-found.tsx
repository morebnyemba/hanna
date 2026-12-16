import Link from 'next/link';
import { SECTIONS } from './_lib/sections';

export default function ShopNotFound() {
  return (
    <div className="mx-auto max-w-2xl px-4 py-20 text-center">
      <p className="text-sm font-semibold text-brand-700">404</p>
      <h1 className="mt-2 text-3xl font-extrabold">We couldn’t find that page</h1>
      <p className="mt-3 text-ink-muted">The product may have sold out or moved. Try one of these departments:</p>
      <ul className="mt-6 flex flex-wrap justify-center gap-2">
        {SECTIONS.map((s) => (
          <li key={s.key}>
            <Link href={`/shop/${s.key}`} className="inline-flex h-11 items-center rounded-xl border border-line px-4 text-sm font-medium hover:bg-surface">
              {s.name}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
