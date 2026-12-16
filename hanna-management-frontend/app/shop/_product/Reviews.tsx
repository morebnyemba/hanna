'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { shopApi, toApiError } from '../_lib/client';
import type { ProductDetail } from '../_lib/types';
import { Button } from '../_ui/Button';
import { Stars } from '../_ui/Stars';

function ReviewForm({ productId, onDone }: { productId: number; onDone: () => void }) {
  const [name, setName] = useState('');
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="mt-4 space-y-3 rounded-2xl border border-line p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!name.trim()) return setError('Enter your name.');
        if (!rating) return setError('Choose a star rating.');
        setBusy(true);
        setError(null);
        try {
          await shopApi.review({ product: productId, reviewer_name: name.trim(), rating, comment: comment.trim() });
          onDone();
        } catch (err) {
          setError(toApiError(err, 'Could not send your review.').message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <fieldset>
        <legend className="text-sm font-semibold">Your rating</legend>
        <div className="mt-1 flex gap-1">
          {[1, 2, 3, 4, 5].map((i) => (
            <button key={i} type="button" onClick={() => setRating(i)} aria-pressed={rating === i} aria-label={`${i} star${i > 1 ? 's' : ''}`} className="rounded p-1">
              <svg viewBox="0 0 20 20" className={cn('h-7 w-7', i <= rating ? 'text-amber-400' : 'text-slate-200')} fill="currentColor" aria-hidden>
                <path d="M10 15.27 16.18 19l-1.64-7.03L20 7.24l-7.19-.61L10 0 7.19 6.63 0 7.24l5.46 4.73L3.82 19z" />
              </svg>
            </button>
          ))}
        </div>
      </fieldset>
      <label className="block text-sm font-semibold">
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} className="mt-1 h-11 w-full rounded-xl border border-line px-3 text-[16px] font-normal sm:text-sm" autoComplete="name" />
      </label>
      <label className="block text-sm font-semibold">
        Review <span className="font-normal text-ink-subtle">(optional)</span>
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={3} className="mt-1 w-full rounded-xl border border-line px-3 py-2 text-[16px] font-normal sm:text-sm" />
      </label>
      {error && <p className="text-sm text-danger">{error}</p>}
      <Button type="submit" disabled={busy}>
        {busy ? 'Sending…' : 'Submit review'}
      </Button>
    </form>
  );
}

export function Reviews({ product }: { product: ProductDetail }) {
  const [writing, setWriting] = useState(false);
  const [sent, setSent] = useState(false);
  return (
    <section aria-labelledby="reviews-heading" className="py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="reviews-heading" className="text-xl font-bold">
            Customer reviews
          </h2>
          {product.rating ? (
            <p className="mt-1 flex items-center gap-2 text-sm text-ink-muted">
              <Stars rating={product.rating} size="md" /> {product.rating} out of 5 · {product.review_count} {product.review_count === 1 ? 'review' : 'reviews'}
            </p>
          ) : (
            <p className="mt-1 text-sm text-ink-muted">No reviews yet. Bought this? Be the first.</p>
          )}
        </div>
        {!writing && !sent && (
          <Button variant="secondary" onClick={() => setWriting(true)}>
            Write a review
          </Button>
        )}
      </div>
      {sent && <p className="mt-4 rounded-xl bg-green-50 p-3 text-sm text-success">Thanks! Your review will appear once it’s approved.</p>}
      {writing && !sent && (
        <ReviewForm
          productId={product.id}
          onDone={() => {
            setSent(true);
            setWriting(false);
          }}
        />
      )}
      {product.reviews.length > 0 && (
        <ul className="mt-6 divide-y divide-line">
          {product.reviews.map((r, i) => (
            <li key={i} className="py-4">
              <div className="flex items-center gap-2">
                <Stars rating={r.rating} />
                <span className="text-sm font-semibold">{r.name}</span>
                {r.verified && <span className="rounded bg-green-50 px-1.5 py-0.5 text-xs font-medium text-success">Verified purchase</span>}
              </div>
              {r.comment && <p className="mt-2 text-sm text-ink-muted">{r.comment}</p>}
              <p className="mt-1 text-xs text-ink-subtle">{new Date(r.date).toLocaleDateString('en-ZW', { day: 'numeric', month: 'short', year: 'numeric' })}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
