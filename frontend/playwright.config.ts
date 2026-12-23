import { defineConfig } from '@playwright/test';
export default defineConfig({
  // The two suites need servers started in different access modes.
  testDir: './e2e', testMatch: process.env.E2E_ACCOUNTS === '1' ? 'accounts.spec.ts' : 'workspace.spec.ts', workers: 1, retries: 0, timeout: 45000,
  reporter: 'list', use: { channel: process.env.PLAYWRIGHT_CHANNEL || 'chromium', baseURL: 'http://localhost:3002', trace: 'off', screenshot: 'off', video: 'off' },
  projects: [
    { name: 'desktop', use: { viewport: { width: process.env.PORTFOLIO_SCREENSHOTS === '1' ? 1600 : 1280, height: 900 } } },
    { name: 'phone', use: { viewport: { width:390, height:844 }, isMobile:true, hasTouch:true } },
    { name: 'narrow', use: { viewport: { width: 768, height: 900 } } },
  ],
});
