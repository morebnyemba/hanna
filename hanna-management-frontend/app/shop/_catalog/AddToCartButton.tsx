'use client';

import { cn } from '@/lib/utils';
import { useCart } from '../_lib/stores';
import type { ProductCardData } from '../_lib/types';
import { Button, ButtonLink } from '../_ui/Button';
import { productHref } from '../_lib/format';

/** Card-level add-to-cart. Products with options or no stock go to the product page. */
export function AddToCartButton({ product, className }: { product: ProductCardData; className?: string }) {
  const add = useCart((s) => s.add);
  const busy = useCart((s) => s.pending.has(`p${product.id}:`));
  if (product.stock_status === 'out_of_stock' || !product.price) {
    return (
      <ButtonLink href={productHref(product.slug)} variant="secondary" size="sm" block className={className}>
        {product.price ? 'Notify me' : 'Ask for price'}
      </ButtonLink>
    );
  }
  if (product.has_variants) {
    return (
      <ButtonLink href={productHref(product.slug)} variant="secondary" size="sm" block className={className}>
        Choose options
      </ButtonLink>
    );
  }
  return (
    <Button
      size="sm"
      block
      className={cn(className)}
      disabled={busy}
      aria-label={`Add ${product.name} to cart`}
      onClick={() =>
        add(product.id, 1, null, {
          name: product.name,
          price: product.price,
          brand: product.brand,
          category: product.category?.name,
          currency: product.currency,
        })
      }
    >
      {busy ? 'Adding…' : 'Add to cart'}
    </Button>
  );
}
