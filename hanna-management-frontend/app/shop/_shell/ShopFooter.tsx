import Image from 'next/image';
import Link from 'next/link';
import { PaymentLogos } from '../_ui/PaymentLogo';
import { whatsappLink } from '../_lib/format';
import { SECTIONS } from '../_lib/sections';
import { WhatsAppIcon } from '../_ui/Icon';

export function ShopFooter() {
  const help = whatsappLink('Hi Hanna, I have a question about the shop.');
  return (
    <footer className="mt-16 border-t border-line bg-surface">
      <div className="mx-auto grid max-w-7xl gap-8 px-4 py-10 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <p className="text-lg font-extrabold">Hanna Shop</p>
          <p className="mt-2 text-sm text-ink-muted">Solar, appliances, phones, Starlink, tech and furniture, delivered across Zimbabwe with warranty.</p>
          {help && (
            <a href={help} target="_blank" rel="noopener noreferrer" className="mt-4 inline-flex items-center gap-2 rounded-xl bg-whatsapp px-4 py-2.5 text-sm font-semibold text-white">
              <WhatsAppIcon /> Chat on WhatsApp
            </a>
          )}
        </div>
        <nav aria-label="Shop departments">
          <p className="text-sm font-bold">Shop</p>
          <ul className="mt-3 space-y-2 text-sm text-ink-muted">
            {SECTIONS.map((s) => (
              <li key={s.key}>
                <Link href={`/shop/${s.key}`} className="hover:text-brand-700">
                  {s.name}
                </Link>
              </li>
            ))}
            <li>
              <Link href="/shop/search?on_sale=1" className="hover:text-brand-700">
                Deals
              </Link>
            </li>
          </ul>
        </nav>
        <nav aria-label="Help">
          <p className="text-sm font-bold">Help</p>
          <ul className="mt-3 space-y-2 text-sm text-ink-muted">
            <li>
              <Link href="/shop/track-order" className="hover:text-brand-700">
                Track your order
              </Link>
            </li>
            <li>
              <Link href="/shop/cart" className="hover:text-brand-700">
                Your cart
              </Link>
            </li>
            <li>
              <Link href="/shop/solar-calculator" className="hover:text-brand-700">
                Solar sizing calculator
              </Link>
            </li>
          </ul>
        </nav>
        <div>
          <p className="text-sm font-bold">Pay securely with</p>
          <PaymentLogos className="mt-3" />
          <p className="mt-3 flex items-center gap-1.5 text-xs text-ink-subtle">
            Secured by
            <Image src="/shop/payments/paynow.svg" alt="Paynow" width={64} height={16} unoptimized className="h-3.5 w-auto" />
            · Prices in US dollars.
          </p>
        </div>
      </div>
      <div className="border-t border-line">
        <p className="mx-auto max-w-7xl px-4 py-4 text-xs text-ink-subtle">
          © {new Date().getFullYear()} Pfungwa Technologies. All rights reserved.
        </p>
      </div>
    </footer>
  );
}
