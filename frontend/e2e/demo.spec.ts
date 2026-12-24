import { test, expect, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

// The steps of docs/demo-walkthrough.md, against a demo that `python3 scripts/demo.py reset` has just set up.
const folder = resolve('../.demo');
const { accounts } = JSON.parse(readFileSync(resolve(folder, 'accounts.json'), 'utf8')) as
  { accounts: { email: string; password: string; workspace: string; role: string }[] };
const [maya, ravi, omar] = accounts;
const own = (name: string) => resolve(folder, 'pdfs/upload-yourself', name);
const button = (page: Page, name: string | RegExp) => page.getByRole('button', { name, exact: true });
test.describe.configure({ mode: 'serial' });

test.beforeEach(({ page }) => {
  page.on('request', request => expect(new URL(request.url()).hostname, 'The demo must stay offline').toBe('localhost'));
});

async function signIn(page: Page, account: typeof maya) {
  await page.goto('/');
  await page.getByLabel('Email', { exact: true }).fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  await button(page, 'Sign in').click();
  await expect(page.getByRole('option', { name: account.workspace })).toHaveCount(1);
  await expect(page.getByText('DEMO MODE')).toBeVisible();
}
/** On a phone, Settings lists its sections first. */
async function openSettings(page: Page, section: string) {
  await button(page, 'Settings').click();
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('button', { name: section, exact: true }).click();
}
const closeSettings = (page: Page) => button(page, 'Close settings').click();
async function ask(page: Page, question: string) {
  await page.getByRole('textbox', { name: 'Your question' }).fill(question);
  await page.keyboard.press('Enter');
  await expect(page.getByText('retrieved excerpts only; no AI answer was generated').last()).toBeVisible();
}
/** Opt-in, so ordinary runs never rewrite the published pictures. */
async function picture(page: Page, name: string) {
  if (process.env.PORTFOLIO_SCREENSHOTS === '1') {
    await page.screenshot({ path: resolve('../docs/screenshots', `${name}.png`), animations: 'disabled' });
  }
}

test('a failed document list is not shown as an empty workspace', async ({ page }) => {
  await page.route('**/api/v1/documents', route => route.abort());
  await signIn(page, maya);
  const start = page.getByRole('region', { name: 'Getting started' });
  await expect(start.getByRole('heading')).toHaveText('Documents could not be loaded');
  await expect(start.getByRole('button')).toHaveCount(0);
  await page.unroute('**/api/v1/documents');
  await page.reload();
  await expect(start.getByRole('heading')).toHaveText('Choose documents to search');
});

test('an admin uploads a PDF, follows an exact citation and reopens the saved conversation', async ({ page }) => {
  await signIn(page, maya);
  const start = page.getByRole('region', { name: 'Getting started' });
  await expect(start.getByRole('heading')).toHaveText('Choose documents to search');
  await button(page, 'Open documents').click();
  const chooser = page.waitForEvent('filechooser');
  await button(page, 'Upload PDF').click();
  await (await chooser).setFiles(own('lyra-remote-work.pdf'));
  await expect(page.getByText('lyra-remote-work.pdf', { exact: true })).toBeVisible();
  await button(page, 'Select All').click();
  await expect(page.getByText('3 of 20 selected')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Ask a question' })).toBeVisible();

  await ask(page, 'How many days are Lyra production backups retained?');
  const source = button(page, /^S1 lyra-backup-policy\.pdf p\.2$/);
  await expect(source).toBeVisible();
  await page.getByText('How many days are Lyra production backups retained?').evaluate(element => element.scrollIntoView({ block: 'center' }));
  await picture(page, 'workspace-desktop');
  await source.click();
  await expect(page.locator('mark')).toContainText('Lyra production backups are retained for 30 days.');
  await picture(page, 'citation-desktop');
  await button(page, 'Close source inspector').click();

  await page.reload();
  await button(page, 'Conversations').click();
  await button(page, 'How many days are Lyra production backups retained?').click();
  await expect(source).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await source.click();
  await expect(page.getByRole('dialog', { name: 'Source inspector' }).locator('mark')).toBeVisible();
  await picture(page, 'citation-phone');
});

test('a reader can ask, but cannot change documents or read the admin\'s conversations', async ({ page }) => {
  await signIn(page, ravi);
  await button(page, 'Select all documents').click();
  await ask(page, 'Who acknowledges a severity 1 incident within 15 minutes?');
  await expect(button(page, /^S1 lyra-incident-response\.pdf p\.1$/)).toBeVisible();
  await button(page, 'Expand Document Sidebar (Cmd+B)').click();
  await expect(page.getByText('lyra-backup-policy.pdf', { exact: true }).first()).toBeVisible();
  for (const name of ['Upload PDF', 'Delete Document', 'Rebuild Index']) await expect(button(page, name)).toHaveCount(0);
  await picture(page, 'reader-desktop');
  await button(page, 'Settings').click();
  await expect(button(page, 'Usage & Plans')).toBeVisible();
  await expect(button(page, 'Members')).toHaveCount(0);
  await closeSettings(page);
  await button(page, 'Conversations').click();
  const saved = page.getByRole('dialog', { name: 'Conversations' });
  await expect(button(page, 'Who acknowledges a severity 1 incident within 15 minutes?')).toBeVisible();
  await expect(saved.getByText('Lyra production backups')).toHaveCount(0);
});

test('the other workspace sees only its own documents, meets its limit and lifts it with a simulated plan', async ({ page }) => {
  await signIn(page, omar);
  await button(page, 'Select all documents').click();
  await ask(page, 'How many days are Lyra production backups retained?');
  await expect(button(page, /^S1 orion-backup-policy\.pdf p\.1$/)).toBeVisible();
  await expect(page.getByText('Orion production backups are retained for 14 days.').first()).toBeVisible();
  await expect(page.getByText('retained for 30 days')).toHaveCount(0);
  await expect(button(page, /^S\d lyra-/)).toHaveCount(0);

  await button(page, 'Expand Document Sidebar (Cmd+B)').click();
  await expect(page.getByRole('heading', { name: 'Document Corpus (10)' })).toBeVisible();
  const upload = async () => {
    const chooser = page.waitForEvent('filechooser');
    await button(page, 'Upload PDF').click();
    await (await chooser).setFiles(own('orion-site-checklist-10.pdf'));
  };
  await upload();
  await expect(page.getByRole('alert').filter({ hasText: 'limit of 10 documents' })).toBeVisible();
  await picture(page, 'limit-desktop');

  await openSettings(page, 'Usage & Plans');
  const usage = page.getByRole('region', { name: 'Workspace usage' });
  await expect(usage.getByText('Limit reached.')).toBeVisible();
  await button(page, 'Switch to Pro').click();
  await expect(usage.getByText('10 of 100', { exact: true })).toBeVisible();
  await page.getByRole('region', { name: 'Simulated billing' }).scrollIntoViewIfNeeded();
  await picture(page, 'billing-desktop');
  await closeSettings(page);
  await upload();
  await expect(page.getByRole('heading', { name: 'Document Corpus (11)' })).toBeVisible();
  await expect(page.getByRole('alert').filter({ hasText: 'limit' })).toHaveCount(0);

  // Going back to Free deletes nothing.
  await openSettings(page, 'Usage & Plans');
  await button(page, 'Cancel plan').click();
  await button(page, 'End billing period').click();
  await expect(usage.getByText('11 of 10', { exact: true })).toBeVisible();
  await closeSettings(page);
  await expect(page.getByRole('heading', { name: 'Document Corpus (11)' })).toBeVisible();
});

test('an invited person joins a second workspace, sees only its documents there, and can leave it', async ({ page, browser }) => {
  await signIn(page, omar);
  await openSettings(page, 'Members');
  const members = page.getByRole('dialog', { name: 'Settings' });
  await members.getByLabel('Email', { exact: true }).fill(maya.email);
  await members.getByLabel('Role', { exact: true }).selectOption('reader');
  await button(page, 'Create link').click();
  const link = await members.getByLabel('Invitation link').inputValue();

  const context = await browser.newContext({ baseURL: 'http://localhost:3002' });
  const invited = await context.newPage();
  await signIn(invited, maya);
  await openSettings(invited, 'Workspace');
  const workspaces = invited.getByRole('region', { name: 'Your workspaces' });
  await expect(workspaces.getByRole('listitem')).toHaveText([`${maya.workspace}AdminOpen now`]);
  await expect(workspaces).toContainText(`ask one of its admins to invite ${maya.email}`);
  await closeSettings(invited);

  await invited.goto(link);
  await button(invited, 'Join workspace').click();
  const menu = invited.getByRole('combobox', { name: 'Workspace', exact: true });
  await expect(menu.locator('option:checked')).toHaveText(omar.workspace);
  await button(invited, 'Expand Document Sidebar (Cmd+B)').click();
  await expect(invited.getByText('orion-backup-policy.pdf', { exact: true })).toBeVisible();
  await expect(invited.getByText(/^lyra-/)).toHaveCount(0);
  for (const name of ['Upload PDF', 'Delete Document']) await expect(button(invited, name)).toHaveCount(0);
  await button(invited, 'Conversations').click();
  await expect(invited.getByText('No saved conversations yet')).toBeVisible();
  await button(invited, 'Close conversations').click();

  // Open the other workspace from Settings, then come back with the menu.
  await openSettings(invited, 'Workspace');
  await button(invited, `Open ${maya.workspace}`).click();
  await expect(menu.locator('option:checked')).toHaveText(maya.workspace);
  await openSettings(invited, 'Members');
  await closeSettings(invited);
  await button(invited, 'Expand Document Sidebar (Cmd+B)').click();
  await expect(invited.getByText('lyra-backup-policy.pdf', { exact: true })).toBeVisible();
  await expect(invited.getByText(/^orion-/)).toHaveCount(0);

  await menu.selectOption({ label: omar.workspace });
  await expect(menu.locator('option:checked')).toHaveText(omar.workspace);
  await openSettings(invited, 'Workspace');
  await expect(button(invited, 'Members')).toHaveCount(0);
  await expect(workspaces.getByRole('listitem')).toHaveCount(2);
  await button(invited, 'Leave workspace').click();
  await button(invited, 'Yes, leave').click();
  await expect(menu.getByRole('option')).toHaveText([maya.workspace]);
  await context.close();
});
