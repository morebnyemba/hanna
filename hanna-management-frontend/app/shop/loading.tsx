export default function Loading() {
  return (
    <div className="mx-auto max-w-7xl px-4 py-6" aria-busy aria-label="Loading">
      <div className="h-4 w-40 animate-pulse rounded bg-surface" />
      <div className="mt-4 h-8 w-72 animate-pulse rounded bg-surface" />
      <ul className="mt-8 grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 xl:grid-cols-4">
        {Array.from({ length: 8 }).map((_, i) => (
          <li key={i} className="overflow-hidden rounded-2xl border border-line">
            <div className="aspect-square animate-pulse bg-surface" />
            <div className="space-y-2 p-3">
              <div className="h-4 animate-pulse rounded bg-surface" />
              <div className="h-4 w-1/2 animate-pulse rounded bg-surface" />
              <div className="h-9 animate-pulse rounded-xl bg-surface" />
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
