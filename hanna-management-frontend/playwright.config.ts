import { defineConfig, devices } from '@playwright/test';

/**
 * Storefront e2e against an in-memory mock of the shop API (e2e/mock-backend.mjs).
 * The app is built with NEXT_PUBLIC_API_URL pointing at the mock, so the mock
 * must be up before `next build` (home is prerendered). Set E2E_SKIP_BUILD=1 to
 * reuse an existing build.
 */
const MOCK = 'http://localhost:4100';
const env = {
  NEXT_PUBLIC_API_URL: MOCK,
  SHOP_API_INTERNAL_URL: MOCK,
  NEXT_PUBLIC_SITE_URL: 'http://localhost:3100',
  NEXT_PUBLIC_WHATSAPP_NUMBER: '263770000000',
  NEXT_TELEMETRY_DISABLED: '1',
  SHOP_REVALIDATE_SECONDS: '1',
  NEXT_IMAGE_UNOPTIMIZED: '1',
};

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: 'http://localhost:3100',
    trace: 'off',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  webServer: [
    { command: 'node e2e/mock-backend.mjs', url: `${MOCK}/crm-api/shop/sections/`, reuseExistingServer: !process.env.CI, env },
    {
      command: process.env.E2E_SKIP_BUILD ? 'npx next start -p 3100' : 'npx next build && npx next start -p 3100',
      url: 'http://localhost:3100/shop',
      timeout: 900_000,
      reuseExistingServer: !process.env.CI,
      env,
    },
  ],
});
