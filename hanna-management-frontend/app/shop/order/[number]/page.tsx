import type { Metadata } from 'next';
import { orderTokenKey } from '../../_lib/format';
import { OrderView } from './OrderView';

type Props = {
  params: Promise<{ number: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = {
  title: 'Your order',
  robots: { index: false, follow: false },
  // The access token is in the URL: never leak it to third parties.
  referrer: 'no-referrer',
};

export default async function OrderPage({ params, searchParams }: Props) {
  const { number } = await params;
  const sp = await searchParams;
  const token = (Array.isArray(sp.t) ? sp.t[0] : sp.t) || '';
  const orderNumber = decodeURIComponent(number);
  // Runs while the HTML parses, before analytics tags load: move the access
  // token out of the address bar so it never reaches GA/Pixel page views,
  // browser history sync or Referer headers.
  const stripToken = `try{var u=new URL(location.href);var t=u.searchParams.get('t');if(t){sessionStorage.setItem(${JSON.stringify(
    orderTokenKey(orderNumber),
  )},t);u.searchParams.delete('t');history.replaceState(history.state,'',u.pathname+u.search+u.hash)}}catch(e){}`;
  return (
    <>
      <script dangerouslySetInnerHTML={{ __html: stripToken }} />
      <OrderView orderNumber={orderNumber} token={token} />
    </>
  );
}
