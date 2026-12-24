import { defineConfig } from '@playwright/test';
const demo = process.env.E2E_DEMO === '1';
export default defineConfig({
  // Each suite needs a server that was started differently.
  testDir: './e2e', testMatch: demo ? 'demo.spec.ts' : process.env.E2E_ACCOUNTS === '1' ? 'accounts.spec.ts' : 'workspace.spec.ts', workers: 1, retries: 0, timeout: 45000,
  reporter: 'list', use: { channel: process.env.PLAYWRIGHT_CHANNEL || 'chromium', baseURL: 'http://localhost:3002', trace: 'off', screenshot: 'off', video: 'off' },
  projects: demo ? [{ name: 'desktop', use: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 } }] : [
    { name: 'desktop', use: { viewport: { width: 1280, height: 900 } } },
    { name: 'phone', use: { viewport: { width:390, height:844 }, isMobile:true, hasTouch:true } },
    { name: 'narrow', use: { viewport: { width: 768, height: 900 } } },
  ],
});
