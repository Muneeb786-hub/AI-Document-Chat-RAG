import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './e2e', workers: 1, retries: 0, timeout: 45000,
  reporter: 'list', use: { channel: 'chromium', baseURL: 'http://localhost:3002', trace: 'off', screenshot: 'off', video: 'off' },
  projects: [
    { name: 'desktop', use: { viewport: { width: process.env.PORTFOLIO_SCREENSHOTS === '1' ? 1600 : 1280, height: 900 } } },
    { name: 'narrow', use: { viewport: { width: 768, height: 900 } } },
  ],
});
