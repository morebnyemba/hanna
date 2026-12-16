import { expect, test } from '@playwright/test';

test.beforeEach(async ({ request }) => {
  await request.post('http://localhost:4100/__reset');
});

test('home merchandises departments, kits, deals and real reviews', async ({ page }) => {
  await page.goto('/shop');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Power your home');
  await expect(page.getByRole('heading', { name: 'Shop by department' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Ready-to-install solar kits' })).toBeVisible();
  const kit = page.getByRole('article').filter({ hasText: '5kW Home Backup Kit' });
  await expect(kit.getByText('Save $380.00')).toBeVisible();
  await expect(kit.getByRole('link', { name: /Order this kit/ })).toHaveAttribute('href', /wa\.me\/263770000000/);
  await expect(page.getByText('−13%').first()).toBeVisible(); // deals surface even when too few for their own rail
  // Sparse departments are merged into one grid instead of near-empty rails.
  await expect(page.getByRole('heading', { name: /Popular in Solar/ })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: /More to explore|Featured products/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'What customers say' })).toBeVisible();
});

test('section listing filters are reflected in the URL', async ({ page, isMobile }) => {
  await page.goto('/shop/solar');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByText('Sold Out Battery').first()).toBeVisible();
  await page.goto('/shop/solar?in_stock=1');
  await expect(page.getByText('5kVA Hybrid Inverter').first()).toBeVisible();
  await expect(page.getByText('Sold Out Battery')).toHaveCount(0);
  if (!isMobile) {
    const robots = await page.locator('meta[name="robots"]').getAttribute('content');
    expect(robots).toContain('noindex');
  }
});

test('product page has structured data and canonical slug redirect', async ({ page }) => {
  await page.goto('/shop/p/1-wrong-slug');
  await expect(page).toHaveURL(/\/shop\/p\/1-5kva-hybrid-inverter$/);
  await expect(page.getByRole('heading', { level: 1, name: '5kVA Hybrid Inverter' })).toBeVisible();
  const ld = await page.locator('script[type="application/ld+json"]').allTextContents();
  const product = ld.map((t) => JSON.parse(t)).find((d) => d['@type'] === 'Product');
  expect(product.offers.price).toBe('850.00');
  expect(product.offers.availability).toBe('https://schema.org/InStock');
});

test('guest can add to cart, check out and pay', async ({ page }) => {
  await page.goto('/shop/p/3-double-door-fridge');
  await page.getByRole('button', { name: /add to cart/i }).first().click();
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByText('Double Door Fridge')).toBeVisible();
  await drawer.getByRole('button', { name: 'Checkout' }).click();

  await expect(page).toHaveURL(/\/shop\/checkout$/);
  await page.getByLabel('Full name').fill('Rudo Moyo');
  await page.getByLabel('Phone (WhatsApp)').fill('0771234567');
  await page.getByRole('radio', { name: /Harare/ }).check();
  await page.getByLabel('Delivery address').fill('12 Test Road, Avondale');
  await expect(page.getByRole('button', { name: /Place order · \$650\.00/ })).toBeVisible(); // 640 + 10 delivery
  await page.getByRole('button', { name: /Place order/ }).click();

  await expect(page).toHaveURL(/\/shop\/order\/WA-[0-9A-F]+$/); // token stripped from the URL
  await expect(page.getByRole('heading', { name: /Approve the payment|Payment received/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Payment received. Thank you!' })).toBeVisible({ timeout: 20_000 });

  // Cart is emptied after the order.
  await page.goto('/shop/cart');
  await expect(page.getByRole('heading', { name: 'Your cart is empty' })).toBeVisible();
});

test('checkout validates required fields inline', async ({ page }) => {
  await page.goto('/shop/p/4-galaxy-a55-smartphone');
  await page.getByRole('button', { name: /add to cart/i }).first().click();
  await page.goto('/shop/checkout');
  await page.getByRole('button', { name: /Place order/ }).click();
  await expect(page.getByText('Enter your full name.')).toBeVisible();
  await expect(page.getByLabel('Full name')).toBeFocused();
});

test('order can be found again with order number and phone', async ({ page, request }) => {
  await request.post('http://localhost:4100/crm-api/shop/cart/items/', { data: { product_id: 2, quantity: 1 } });
  const res = await request.post('http://localhost:4100/crm-api/shop/checkout/', {
    data: { full_name: 'Rudo Moyo', phone: '0771234567', delivery_method: 'collection', pickup_location_id: 1 },
  });
  const { order_number } = await res.json();
  await page.goto('/shop/track-order');
  await page.getByLabel('Order number').fill(order_number);
  await page.getByLabel('Phone or email').fill('0771234567');
  await page.getByRole('button', { name: 'Find my order' }).click();
  await expect(page).toHaveURL(new RegExp(`/shop/order/${order_number}$`));
  await expect(page.getByText(order_number).first()).toBeVisible();
  await expect(page.getByText('Hanna Store')).toBeVisible();
});

test('robots and sitemap are served', async ({ request }) => {
  const robots = await (await request.get('/robots.txt')).text();
  expect(robots).toContain('Disallow: /admin');
  const sitemap = await (await request.get('/sitemap.xml')).text();
  expect(sitemap).toContain('/shop/p/1-5kva-hybrid-inverter');
});
