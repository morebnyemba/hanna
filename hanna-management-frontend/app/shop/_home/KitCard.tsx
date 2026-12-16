import Image from 'next/image';
import Link from 'next/link';
import { formatMoney, productHref, whatsappLink } from '../_lib/format';
import type { SolarKit } from '../_lib/types';
import { ButtonLink } from '../_ui/Button';
import { Icon, WhatsAppIcon } from '../_ui/Icon';
import { ProductPlaceholder } from '../_ui/Placeholder';

export function KitCard({ kit }: { kit: SolarKit }) {
  const wa = whatsappLink(`Hi Hanna, I'm interested in the ${kit.name} (${kit.system_size}kW) solar kit at ${formatMoney(kit.price, kit.currency)}.`);
  const shown = kit.items.slice(0, 5);
  return (
    <article className="flex h-full flex-col overflow-hidden rounded-3xl border border-amber-200 bg-white shadow-sm">
      <div className="relative aspect-[16/10] bg-gradient-to-br from-amber-100 via-orange-50 to-white">
        {kit.image ? (
          <Image src={kit.image.url} alt="" fill sizes="(min-width: 1024px) 400px, 90vw" className="object-contain p-4" />
        ) : (
          <ProductPlaceholder section="solar" name={kit.name} className="bg-none" />
        )}
        <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-ink px-3 py-1 text-xs font-bold text-white">
          <Icon name="bolt" className="h-3.5 w-3.5" /> {Number(kit.system_size)}kW system
        </span>
        {kit.saving && (
          <span className="absolute right-3 top-3 rounded-full bg-sale px-3 py-1 text-xs font-bold text-white">
            Save {formatMoney(kit.saving, kit.currency)}
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-3 p-5">
        <h3 className="text-lg font-extrabold leading-tight">{kit.name}</h3>
        <ul className="space-y-1 text-sm text-ink-muted">
          {shown.map((i) => (
            <li key={i.name} className="flex gap-2">
              <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-success" />
              <span>
                {i.quantity > 1 && <strong className="text-ink">{i.quantity} × </strong>}
                {i.slug ? (
                  <Link href={productHref(i.slug)} className="hover:text-brand-700 hover:underline">
                    {i.name}
                  </Link>
                ) : (
                  i.name
                )}
              </span>
            </li>
          ))}
          {kit.items.length > shown.length && <li className="pl-6">+ {kit.items.length - shown.length} more</li>}
        </ul>
        <div className="mt-auto">
          <p className="flex flex-wrap items-baseline gap-2">
            <span className="text-2xl font-extrabold tabular-nums">{formatMoney(kit.price, kit.currency)}</span>
            {kit.saving && kit.parts_total && (
              <span className="text-sm text-ink-subtle line-through tabular-nums">
                <span className="sr-only">Parts bought separately </span>
                {formatMoney(kit.parts_total, kit.currency)}
              </span>
            )}
          </p>
          <p className="text-xs text-ink-muted">Professional installation available</p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {wa && (
              <ButtonLink href={wa} variant="whatsapp" size="md">
                <WhatsAppIcon className="h-4 w-4" /> Order this kit
              </ButtonLink>
            )}
            <ButtonLink href="/shop/solar-calculator" variant="secondary" size="md">
              Is it right for me?
            </ButtonLink>
          </div>
        </div>
      </div>
    </article>
  );
}
