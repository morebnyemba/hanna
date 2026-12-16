'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { SECTIONS } from '../_lib/sections';
import { useCart } from '../_lib/stores';
import { Button, ButtonLink } from '../_ui/Button';
import { Sheet } from '../_ui/Sheet';
import { CartLines, CartTotals, CouponForm } from './CartLines';

export function CartDrawer() {
  const router = useRouter();
  const open = useCart((s) => s.open);
  const setOpen = useCart((s) => s.setOpen);
  const cart = useCart((s) => s.cart);
  const loaded = useCart((s) => s.loaded);
  const empty = !cart || cart.items.length === 0;

  return (
    <Sheet
      open={open}
      onOpenChange={setOpen}
      title={empty ? 'Your cart' : `Your cart (${cart?.item_count})`}
      footer={
        !empty && cart ? (
          <div className="space-y-3">
            <CartTotals cart={cart} />
            <Button
              block
              size="lg"
              disabled={!cart.can_checkout}
              onClick={() => {
                setOpen(false);
                router.push('/shop/checkout');
              }}
            >
              Checkout
            </Button>
            {!cart.can_checkout && <p className="text-center text-xs text-danger">Fix the items marked above to continue.</p>}
            <ButtonLink href="/shop/cart" variant="ghost" block onClick={() => setOpen(false)}>
              View cart
            </ButtonLink>
          </div>
        ) : undefined
      }
    >
      {!loaded ? (
        <div className="space-y-4 p-5" aria-busy>
          {[0, 1].map((i) => (
            <div key={i} className="flex gap-3">
              <div className="h-20 w-20 animate-pulse rounded-xl bg-surface" />
              <div className="flex-1 space-y-2">
                <div className="h-4 w-3/4 animate-pulse rounded bg-surface" />
                <div className="h-4 w-1/3 animate-pulse rounded bg-surface" />
              </div>
            </div>
          ))}
        </div>
      ) : empty ? (
        <div className="p-6 text-center">
          <p className="text-base font-semibold">Your cart is empty</p>
          <p className="mt-1 text-sm text-ink-muted">Find something you like:</p>
          <ul className="mt-4 grid grid-cols-2 gap-2">
            {SECTIONS.map((s) => (
              <li key={s.key}>
                <Link href={`/shop/${s.key}`} onClick={() => setOpen(false)} className="flex h-11 items-center justify-center rounded-xl border border-line text-sm font-medium hover:bg-surface">
                  {s.name}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        cart && (
          <div className="px-5">
            <CartLines cart={cart} compact onNavigate={() => setOpen(false)} />
            <div className="border-t border-line py-4">
              <CouponForm />
            </div>
          </div>
        )
      )}
    </Sheet>
  );
}
