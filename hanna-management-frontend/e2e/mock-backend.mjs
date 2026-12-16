/**
 * Minimal in-memory stand-in for the Django shop API, for e2e tests.
 * One global cart/order book; POST /__reset clears it between tests.
 * Mirrors the response shapes of /crm-api/shop/* closely enough for the UI.
 */
import http from 'node:http';

const PORT = Number(process.env.MOCK_PORT || 4100);

const card = (id, name, section, price, extra = {}) => ({
  id,
  slug: `${id}-${name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '')}`,
  name,
  brand: extra.brand || 'Hanna',
  sku: `SKU-${id}`,
  summary: `${name} with warranty.`,
  price,
  compare_at_price: extra.compare_at_price || null,
  discount_percent: extra.discount_percent || null,
  currency: 'USD',
  stock_status: extra.stock_status || 'in_stock',
  stock_left: null,
  section,
  category: { id: 1, name: section },
  image: extra.noImage ? null : { url: `http://localhost:${PORT}/media/${section}-${id}.svg`, alt: name },
  tags: [],
  rating: 4.5,
  review_count: 2,
  has_variants: false,
  featured: true,
  product_type: 'hardware',
});

const PRODUCTS = [
  card(1, '5kVA Hybrid Inverter', 'solar', '850.00', { compare_at_price: '950.00', discount_percent: 11 }),
  card(2, '550W Solar Panel', 'solar', '120.00'),
  card(3, 'Double Door Fridge', 'appliances', '640.00', { brand: 'Samsung' }),
  card(4, 'Galaxy A55 Smartphone', 'phones', '399.00', { brand: 'Samsung' }),
  card(5, 'Sold Out Battery', 'solar', '1200.00', { stock_status: 'out_of_stock', noImage: true }),
  card(6, 'Lithium Battery 5kWh', 'solar', '1450.00', { brand: 'Pylontech' }),
  card(7, 'Starlink Standard Kit', 'starlink', '450.00', { brand: 'Starlink' }),
  card(8, '55" Smart TV', 'tech', '520.00', { brand: 'Hisense', compare_at_price: '599.00', discount_percent: 13 }),
];

const COLORS = { solar: ['#f59e0b', '#fde68a'], appliances: ['#0284c7', '#bae6fd'], phones: ['#7c3aed', '#ddd6fe'], starlink: ['#334155', '#cbd5e1'], tech: ['#059669', '#a7f3d0'], furniture: ['#e11d48', '#fecdd3'] };
function productSvg(section) {
  const [c, light] = COLORS[section] || ['#4f46e5', '#c7d2fe'];
  const shapes = {
    solar: `<rect x="60" y="70" width="280" height="200" rx="10" fill="${c}"/><g stroke="${light}" stroke-width="4">${[1, 2, 3].map((i) => `<line x1="${60 + i * 70}" y1="70" x2="${60 + i * 70}" y2="270"/>`).join('')}<line x1="60" y1="170" x2="340" y2="170"/></g><rect x="185" y="270" width="30" height="70" fill="#94a3b8"/>`,
    appliances: `<rect x="120" y="40" width="160" height="320" rx="16" fill="${c}"/><line x1="120" y1="150" x2="280" y2="150" stroke="${light}" stroke-width="6"/><rect x="250" y="80" width="10" height="40" rx="4" fill="${light}"/><rect x="250" y="180" width="10" height="60" rx="4" fill="${light}"/>`,
    phones: `<rect x="135" y="40" width="130" height="320" rx="24" fill="#0f172a"/><rect x="145" y="60" width="110" height="270" rx="12" fill="${c}"/><circle cx="200" cy="345" r="6" fill="${light}"/>`,
    starlink: `<ellipse cx="200" cy="160" rx="130" ry="90" fill="${light}" stroke="${c}" stroke-width="10"/><rect x="190" y="240" width="20" height="110" fill="${c}"/><rect x="140" y="345" width="120" height="14" rx="6" fill="${c}"/>`,
    tech: `<rect x="50" y="80" width="300" height="190" rx="10" fill="#0f172a"/><rect x="62" y="92" width="276" height="166" rx="4" fill="${c}"/><rect x="170" y="270" width="60" height="50" fill="#475569"/><rect x="120" y="318" width="160" height="12" rx="6" fill="#475569"/>`,
  };
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><rect width="400" height="400" fill="white"/>${shapes[section] || shapes.tech}</svg>`;
}

const SECTIONS = ['solar', 'appliances', 'phones', 'starlink', 'tech', 'furniture'].map((key) => ({
  key,
  name: key[0].toUpperCase() + key.slice(1),
  description: '',
  count: PRODUCTS.filter((p) => p.section === key).length,
  categories: [],
  collections: [],
}));

let state;
function reset() {
  state = { cart: [], nextLine: 1, orders: new Map(), keys: new Map() };
}
reset();

const money = (n) => n.toFixed(2);

function representCart() {
  const items = state.cart.map((l) => {
    const p = PRODUCTS.find((x) => x.id === l.product_id);
    return {
      id: l.id,
      product_id: p.id,
      variant_id: null,
      slug: p.slug,
      name: p.name,
      variant_name: null,
      sku: p.sku,
      image: null,
      unit_price: p.price,
      quantity: l.quantity,
      line_total: money(Number(p.price) * l.quantity),
      stock_status: p.stock_status,
      max_quantity: 10,
      issue: null,
      category: p.section,
      brand: p.brand,
    };
  });
  const subtotal = items.reduce((s, l) => s + Number(l.line_total), 0);
  return {
    id: 1,
    items,
    item_count: items.reduce((s, l) => s + l.quantity, 0),
    currency: 'USD',
    subtotal: money(subtotal),
    discount: '0.00',
    total: money(subtotal),
    coupon: null,
    can_checkout: items.length > 0,
  };
}

const ZONES = [{ id: 1, name: 'Harare', description: 'Greater Harare', fee: '10.00', free_over: '1000.00', estimated_days: '1–2 days' }];
const PICKUPS = [{ id: 1, name: 'Hanna Store', address: '1 Main St, Harare', opening_hours: 'Mon–Fri 8–5', phone: '' }];

function quote(method, zoneId) {
  const cart = representCart();
  const zone = ZONES.find((z) => z.id === Number(zoneId));
  let fee = 0;
  if (method === 'delivery' && zone) fee = Number(cart.subtotal) >= Number(zone.free_over) ? 0 : Number(zone.fee);
  return {
    subtotal: cart.subtotal,
    discount: '0.00',
    delivery_fee: money(fee),
    total: money(Number(cart.subtotal) + fee),
    currency: 'USD',
    delivery_priced: method !== 'delivery' || !!zone,
  };
}

function orderSummary(o) {
  const paid = o.paidAt && Date.now() >= o.paidAt;
  return {
    order_number: o.number,
    state: paid ? 'paid' : 'awaiting_payment',
    payment_status: paid ? 'paid' : 'pending',
    created_at: new Date().toISOString(),
    reservation_expires_at: new Date(o.created + 30 * 60_000).toISOString(),
    currency: 'USD',
    subtotal: o.totals.subtotal,
    discount: '0.00',
    delivery_fee: o.totals.delivery_fee,
    total: o.totals.total,
    items: o.items,
    delivery_method: o.body.delivery_method,
    delivery_zone: o.body.delivery_method === 'delivery' ? 'Harare' : null,
    delivery_estimate: o.body.delivery_method === 'delivery' ? '1–2 days' : null,
    pickup_location: o.body.delivery_method === 'collection' ? PICKUPS[0] : null,
    dispatch_date: null,
    tracking_number: null,
    latest_payment: null,
    contact_name: o.body.full_name,
    contact_phone: o.phone,
    contact_email: o.body.email || '',
    delivery_address: o.body.address,
    delivery_city: o.body.city,
  };
}

function send(res, status, body, origin) {
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': origin || '*',
    'Access-Control-Allow-Credentials': 'true',
  });
  res.end(JSON.stringify(body));
}

const server = http.createServer(async (req, res) => {
  const origin = req.headers.origin;
  if (req.method === 'OPTIONS') {
    res.writeHead(204, {
      'Access-Control-Allow-Origin': origin || '*',
      'Access-Control-Allow-Credentials': 'true',
      'Access-Control-Allow-Methods': 'GET,POST,PATCH,DELETE,OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Accept, Idempotency-Key, X-Shop-Server-Key',
    });
    return res.end();
  }
  const url = new URL(req.url, `http://localhost:${PORT}`);
  const path = url.pathname;
  let body = {};
  if (req.method !== 'GET') {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    try {
      body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString()) : {};
    } catch {
      body = {};
    }
  }
  const ok = (b, s = 200) => send(res, s, b, origin);
  let m;

  if (path === '/__reset') return reset(), ok({ ok: true });
  if ((m = path.match(/^\/media\/([a-z]+)-\d+\.svg$/))) {
    res.writeHead(200, { 'Content-Type': 'image/svg+xml', 'Cache-Control': 'public, max-age=3600' });
    return res.end(productSvg(m[1]));
  }
  if (path === '/crm-api/shop/home/') {
    const img = (key) => {
      const p = PRODUCTS.find((x) => x.section === key && x.image);
      return p ? p.image : null;
    };
    return ok({
      sections: SECTIONS.map((s) => ({ key: s.key, image: img(s.key) })),
      kits: [
        {
          id: 1, name: '5kW Home Backup Kit', system_size: '5.00', description: '', price: '2400.00', currency: 'USD',
          parts_total: '2780.00', saving: '380.00', image: PRODUCTS[0].image,
          items: [
            { name: '5kVA Hybrid Inverter', quantity: 1, slug: PRODUCTS[0].slug },
            { name: '550W Solar Panel', quantity: 4, slug: PRODUCTS[1].slug },
            { name: 'Lithium Battery 5kWh', quantity: 1, slug: PRODUCTS[5].slug },
          ],
        },
        {
          id: 2, name: '3kW Starter Kit', system_size: '3.00', description: '', price: '1500.00', currency: 'USD',
          parts_total: null, saving: null, image: null,
          items: [{ name: '3kVA Inverter', quantity: 1, slug: null }, { name: '550W Solar Panel', quantity: 2, slug: PRODUCTS[1].slug }],
        },
      ],
      brands: ['Hanna', 'Samsung', 'Pylontech', 'Hisense', 'Starlink'].map((name) => ({ name, count: PRODUCTS.filter((p) => p.brand === name).length })),
      reviews: {
        average: 4.7,
        count: 12,
        highlights: [
          { name: 'Tendai', rating: 5, comment: 'Installed in a day and we have had no ZESA worries since.', verified: true, product_name: PRODUCTS[0].name, product_slug: PRODUCTS[0].slug },
          { name: 'Chipo', rating: 5, comment: 'Fridge arrived the next morning, well packed.', verified: true, product_name: PRODUCTS[2].name, product_slug: PRODUCTS[2].slug },
          { name: 'Farai', rating: 4, comment: 'Good phone, fair price, paid with EcoCash easily.', verified: false, product_name: PRODUCTS[3].name, product_slug: PRODUCTS[3].slug },
        ],
      },
    });
  }
  if (path === '/crm-api/shop/sections/') return ok({ sections: SECTIONS });
  if (path === '/crm-api/shop/sitemap/') return ok({ products: PRODUCTS.map((p) => ({ slug: p.slug, updated_at: null })), categories: [] });
  if (path === '/crm-api/shop/suggest/') {
    const q = (url.searchParams.get('q') || '').toLowerCase();
    return ok({ products: PRODUCTS.filter((p) => p.name.toLowerCase().includes(q)).slice(0, 6), categories: [] });
  }
  if (path === '/crm-api/shop/products/') {
    let list = [...PRODUCTS];
    const sp = url.searchParams;
    if (sp.get('section')) list = list.filter((p) => p.section === sp.get('section'));
    if (sp.get('q')) list = list.filter((p) => p.name.toLowerCase().includes(sp.get('q').toLowerCase()));
    if (sp.get('in_stock') === '1') list = list.filter((p) => p.stock_status !== 'out_of_stock');
    if (sp.get('on_sale') === '1') list = list.filter((p) => p.compare_at_price);
    if (sp.get('sort') === 'price_asc') list.sort((a, b) => Number(a.price) - Number(b.price));
    return ok({
      count: list.length,
      page: 1,
      pages: 1,
      page_size: 24,
      sort: sp.get('sort') || 'featured',
      results: list,
      facets: {
        categories: [],
        brands: [...new Set(list.map((p) => p.brand))].map((name) => ({ name, count: list.filter((p) => p.brand === name).length })),
        price: { min: '0', max: '2000' },
        in_stock_count: list.filter((p) => p.stock_status !== 'out_of_stock').length,
        on_sale_count: list.filter((p) => p.compare_at_price).length,
      },
    });
  }
  if ((m = path.match(/^\/crm-api\/shop\/products\/(\d+)\/$/))) {
    const p = PRODUCTS.find((x) => x.id === Number(m[1]));
    if (!p) return ok({ error: 'Product not found' }, 404);
    return ok({
      ...p,
      description: `${p.name}. Full description.`,
      images: [],
      variants: [],
      specs: [{ label: 'Warranty', value: '2 years' }],
      breadcrumbs: [{ id: 1, name: p.section, slug: p.section, section: p.section }],
      warranty: { label: '2-year warranty', days: 730, terms: '' },
      reviews: [{ name: 'Tendai', rating: 5, comment: 'Works great', verified: true, date: '2026-11-01' }],
      related: PRODUCTS.filter((x) => x.section === p.section && x.id !== p.id),
      compatible: [],
      updated_at: null,
    });
  }
  if (path === '/crm-api/shop/cart/') return ok(representCart());
  if (path === '/crm-api/shop/cart/items/' && req.method === 'POST') {
    const p = PRODUCTS.find((x) => x.id === Number(body.product_id));
    if (!p) return ok({ error: 'This product is no longer available.' }, 404);
    if (p.stock_status === 'out_of_stock') return ok({ error: 'Sorry, this is out of stock.', code: 'out_of_stock' }, 409);
    const line = state.cart.find((l) => l.product_id === p.id);
    if (line) line.quantity += Number(body.quantity || 1);
    else state.cart.push({ id: state.nextLine++, product_id: p.id, quantity: Number(body.quantity || 1) });
    return ok(representCart());
  }
  if ((m = path.match(/^\/crm-api\/shop\/cart\/items\/(\d+)\/$/))) {
    const line = state.cart.find((l) => l.id === Number(m[1]));
    if (!line) return ok({ error: 'That item is not in your cart.' }, 404);
    if (req.method === 'DELETE' || Number(body.quantity) === 0) state.cart = state.cart.filter((l) => l !== line);
    else line.quantity = Number(body.quantity);
    return ok(representCart());
  }
  if (path === '/crm-api/shop/cart/coupon/') return ok({ error: 'That code is not valid.' }, 404);
  if (path === '/crm-api/shop/checkout/options/') {
    return ok({
      delivery_zones: ZONES,
      pickup_locations: PICKUPS,
      stock_hold_minutes: 30,
      payment_methods: [
        { key: 'ecocash', name: 'EcoCash' },
        { key: 'innbucks', name: 'InnBucks' },
      ],
    });
  }
  if (path === '/crm-api/shop/checkout/quote/') return ok(quote(body.delivery_method, body.delivery_zone_id));
  if (path === '/crm-api/shop/checkout/') {
    const key = req.headers['idempotency-key'];
    if (key && state.keys.has(key)) {
      const o = state.orders.get(state.keys.get(key));
      return ok({ success: true, created: false, order_number: o.number, order_token: o.token, amount: o.totals.total, currency: 'USD', order: orderSummary(o) });
    }
    if (!state.cart.length) return ok({ error: 'Your cart is empty.', code: 'empty_cart', field_errors: {} }, 400);
    const digits = String(body.phone || '').replace(/\D/g, '');
    if (digits.length < 9) return ok({ error: 'Enter a valid phone number.', field_errors: { phone: 'Enter a valid phone number.' } }, 400);
    const number = `WA-${Math.random().toString(16).slice(2, 10).toUpperCase()}`;
    const cart = representCart();
    const o = {
      number,
      token: `tok-${number}`,
      body,
      phone: `263${digits.replace(/^0/, '').slice(-9)}`,
      created: Date.now(),
      totals: quote(body.delivery_method, body.delivery_zone_id),
      items: cart.items.map((l) => ({ name: l.name, sku: l.sku, quantity: l.quantity, unit_price: l.unit_price, total: l.line_total, product_id: l.product_id })),
      paidAt: null,
    };
    state.orders.set(number, o);
    if (key) state.keys.set(key, number);
    state.cart = [];
    return ok({ success: true, created: true, order_number: number, order_token: o.token, amount: o.totals.total, currency: 'USD', order: orderSummary(o) }, 201);
  }
  if (path === '/crm-api/shop/orders/lookup/') {
    const o = state.orders.get(String(body.order_number || '').toUpperCase());
    const digits = String(body.contact || '').replace(/\D/g, '');
    if (!o || !digits || !o.phone.endsWith(digits.replace(/^0/, '').slice(-9))) return ok({ error: "We couldn't find an order with those details." }, 404);
    return ok({ order_number: o.number, order_token: o.token });
  }
  if ((m = path.match(/^\/crm-api\/shop\/orders\/([^/]+)\/pay\/$/))) {
    const o = state.orders.get(decodeURIComponent(m[1]));
    if (!o || body.token !== o.token) return ok({ error: 'This order link is invalid or has expired.' }, 404);
    o.paidAt = Date.now() + 1500; // "customer approves" shortly after the prompt
    return ok({ success: true, payment_reference: `PAY-${o.number}`, instructions: 'Check your phone and enter your EcoCash PIN.' });
  }
  if ((m = path.match(/^\/crm-api\/shop\/orders\/([^/]+)\/$/))) {
    const o = state.orders.get(decodeURIComponent(m[1]));
    if (!o || url.searchParams.get('token') !== o.token) return ok({ error: 'This order link is invalid or has expired.' }, 404);
    return ok(orderSummary(o));
  }
  return ok({ error: `mock: no route for ${req.method} ${path}` }, 404);
});

server.listen(PORT, () => console.log(`mock shop backend on :${PORT}`));
