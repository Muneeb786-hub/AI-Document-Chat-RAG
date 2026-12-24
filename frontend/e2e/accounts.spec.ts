import { test, expect, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

// Needs a disposable accounts-mode server whose first admin was just created.
const linksFile = process.env.ACCOUNTS_LINKS_FILE;
if (!linksFile) throw new Error('Set ACCOUNTS_LINKS_FILE to the links file of a disposable accounts workspace');
const password = 'synthetic orchard lantern 42';
const replacement = 'different synthetic harbour 77';
const admin = 'admin@example.test';
test.describe.configure({ mode: 'serial' });

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
async function choosePassword(page: Page, value: string, submit: string) {
  await page.getByLabel('New password', { exact: true }).fill(value);
  await page.getByLabel('Repeat new password', { exact: true }).fill(value);
  await button(page, submit).click();
}
async function signIn(page: Page, email: string, value = password) {
  await page.goto('/');
  await page.getByLabel('Email', { exact: true }).fill(email);
  await page.getByLabel('Password', { exact: true }).fill(value);
  await button(page, 'Sign in').click();
}
async function invite(page: Page, email: string, role: string) {
  await button(page, 'Members').click();
  const dialog = page.getByRole('dialog', { name: 'Workspace members' });
  await dialog.getByLabel('Email', { exact: true }).fill(email);
  await dialog.getByLabel('Role', { exact: true }).selectOption(role);
  await button(page, 'Create link').click();
  const link = await dialog.getByLabel('Invitation link').inputValue();
  await button(page, 'Close').click();
  return link;
}
const fitsWidth = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);

test('activate the first admin, sign in, and stay signed in after a reload', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop', 'The activation link works once');
  const link = readFileSync(linksFile, 'utf8').trim().split('\t')[1];
  await page.goto(new URL(link).pathname + new URL(link).hash);
  await choosePassword(page, 'too short', 'Save password');
  await expect(page.getByRole('alert').filter({ hasText: 'at least 15' })).toBeVisible();
  await choosePassword(page, password, 'Save password');
  await expect(page.getByRole('status')).toContainText('You can now sign in');
  expect(page.url()).not.toContain('token');
  await page.getByRole('link', { name: 'Go to sign in' }).click();
  await page.getByLabel('Email', { exact: true }).fill(admin);
  await page.getByLabel('Password', { exact: true }).fill('wrong password here');
  await button(page, 'Sign in').click();
  await expect(page.getByRole('alert').filter({ hasText: 'incorrect' })).toBeVisible();
  await page.getByLabel('Password', { exact: true }).fill(password);
  await button(page, 'Sign in').click();
  await expect(button(page, 'Members')).toBeVisible();
  await page.reload();
  await expect(button(page, 'Members')).toBeVisible();
  expect(await page.evaluate(() => document.cookie + JSON.stringify({ ...localStorage, ...sessionStorage }))).not.toContain('session=');
});

test('invite a reader, who can ask but not change documents, then remove them', async ({ page, browser }, info) => {
  const email = `reader-${info.project.name}@example.test`;
  await signIn(page, admin);
  await button(page, 'Load Sample Document').click();
  const link = await invite(page, email, 'reader');
  expect(await fitsWidth(page)).toBe(true);

  const context = await browser.newContext({ viewport: page.viewportSize(), baseURL: 'http://localhost:3002' });
  const reader = await context.newPage();
  await reader.goto(link);
  await expect(reader.getByRole('heading', { name: /^Join / })).toBeVisible();
  await reader.getByLabel('Your name').fill('Synthetic Reader');
  await choosePassword(reader, password, 'Create account and join');
  await expect(button(reader, 'Account')).toBeVisible();
  await expect(button(reader, 'Members')).toHaveCount(0);
  expect(await fitsWidth(reader)).toBe(true);
  await button(reader, 'Expand Document Sidebar (Cmd+B)').click();
  await expect(reader.getByText('demo_transformer_excerpt.pdf', { exact: true }).first()).toBeVisible();
  for (const name of ['Upload PDF', 'Delete Document', 'Rebuild Index']) await expect(button(reader, name)).toHaveCount(0);
  await reader.getByTitle('Include in RAG query').first().click();
  await button(reader, 'Collapse Sidebar (Cmd+B)').click();
  await reader.getByRole('textbox').fill('What does multi-head attention project?');
  await reader.getByRole('textbox').press('Enter');
  await expect(reader.getByRole('button', { name: /^S1 demo_transformer_excerpt/ })).toBeVisible();

  // The answer survives a reload, for this person only.
  await reader.reload();
  await button(reader, 'Conversations').click();
  const saved = reader.getByRole('dialog', { name: 'Your conversations' });
  await saved.getByRole('button', { name: 'Rename What does multi-head attention project?' }).click();
  await saved.getByLabel('Title').fill('Attention notes');
  await button(reader, 'Save').click();
  expect(await fitsWidth(reader)).toBe(true);
  await button(reader, 'Attention notes').click();
  await reader.getByRole('button', { name: /^S1 demo_transformer_excerpt/ }).click();
  await expect(reader.locator('mark').first()).toBeVisible();
  await reader.getByRole('button', { name: 'Close source inspector' }).click();

  // Rewriting needs a live provider, so the server's reply is scripted here. Its own tests cover the rest.
  const asked: Record<string, unknown>[] = [];
  await reader.route('**/chat/stream', route => {
    asked.push(route.request().postDataJSON());
    const events = asked.length === 1 ? [{ searched_for: 'What does attention project?' }, { token: 'First' }] : [{ follow_up_failed: true }, { token: 'Second' }];
    return route.fulfill({ contentType: 'text/event-stream', body: [...events.map(event => JSON.stringify(event)), '[DONE]'].map(data => `data: ${data}\n\n`).join('') });
  });
  await button(reader, 'Expand Document Sidebar (Cmd+B)').click();
  await reader.getByTitle('Include in RAG query').first().click();
  await button(reader, 'Collapse Sidebar (Cmd+B)').click();
  await reader.getByRole('textbox').fill('And that?');
  await reader.getByRole('textbox').press('Enter');
  await expect(reader.getByText('What does attention project?')).toBeVisible();
  await button(reader, 'Ask my exact words instead').click();
  await expect(reader.getByText('Your earlier questions could not be used')).toBeVisible();
  expect(asked.map(body => [body.query, body.exact_wording])).toEqual([['And that?', undefined], ['And that?', true]]);
  expect(asked[0].conversation_id).toBe(asked[1].conversation_id);
  await reader.unroute('**/chat/stream');

  await button(page, 'Conversations').click();
  await expect(page.getByText('No saved conversations yet')).toBeVisible();
  await button(page, 'Close').click();
  await button(reader, 'Conversations').click();
  await button(reader, 'Delete Attention notes').click();
  await button(reader, 'Yes, delete').click();
  await expect(reader.getByText('No saved conversations yet')).toBeVisible();
  await button(reader, 'Close').click();
  await expect(reader.getByRole('button', { name: /^S1 / })).toHaveCount(0);

  // Every member sees the workspace totals, without costs or other people's counts.
  await button(reader, 'Account').click();
  const usage = reader.getByRole('region', { name: 'Workspace usage' });
  await expect(usage.getByText(/^0 of [\d,]+$/)).toBeVisible();
  await expect(usage.getByText(/^[1-9]\d* of [\d,]+$/)).toBeVisible();
  await expect(usage.getByText(/of [\d,]+ MB$/)).toBeVisible();
  await expect(usage.getByText('(simulated)')).toBeVisible();
  await expect(reader.getByRole('region', { name: 'Simulated billing' })).toHaveCount(0);
  await expect(usage).not.toContainText('$');
  await expect(usage).not.toContainText(admin);
  expect(await fitsWidth(reader)).toBe(true);
  await button(reader, 'Close').click();

  // The same link cannot be used again.
  const second = await context.newPage();
  await second.goto(link);
  await expect(second.getByRole('alert').filter({ hasText: 'already used' })).toBeVisible();

  await button(page, 'Members').click();
  await button(page, `Remove ${email}`).click();
  await button(page, 'Yes, remove').click();
  await expect(page.getByText(email)).toHaveCount(0);
  await reader.reload();
  await expect(reader.getByRole('heading', { name: 'No workspace yet' })).toBeVisible();
  await button(reader, 'Sign out').click();
  await expect(reader.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await context.close();
});

test('an admin runs a simulated subscription from upgrade to expiry', async ({ page }) => {
  const outside: string[] = [];
  page.on('request', request => { if (new URL(request.url()).hostname !== 'localhost') outside.push(request.url()); });
  await signIn(page, admin);
  await button(page, 'Account').click();
  const usage = page.getByRole('region', { name: 'Workspace usage' });
  const billing = page.getByRole('region', { name: 'Simulated billing' });
  await expect(billing.getByText('nothing is charged')).toBeVisible();
  await expect(billing.getByText('$39/month demo price')).toBeVisible();
  const before = await usage.getByText(/^[\d,]+ of [\d,]+$/).allTextContents();
  await button(page, 'Switch to Pro').click();
  await expect(usage.getByText('Plan: Pro')).toBeVisible();
  await button(page, 'Switch to Team').click();
  await expect(usage.getByText('0 of 2,000', { exact: true })).toBeVisible();
  await button(page, 'Simulate failed payment').click();
  await expect(billing.getByRole('status')).toContainText('payment failed');
  await expect(button(page, 'Switch to Pro')).toHaveCount(0);
  await button(page, 'Simulate successful payment').click();
  await button(page, 'Switch to Pro').click();
  await expect(billing.getByRole('status')).toContainText('Team changes to Pro');
  await button(page, 'End billing period').click();
  await expect(usage.getByText('Plan: Pro')).toBeVisible();

  // The plan is stored on the server, so it survives a reload.
  await page.reload();
  await button(page, 'Account').click();
  await expect(usage.getByText('Plan: Pro')).toBeVisible();
  await button(page, 'Cancel plan').click();
  await expect(billing.getByRole('status')).toContainText('Cancelled');
  await button(page, 'End billing period').click();
  await expect(billing.getByRole('status')).toContainText('subscription ended');
  expect(await usage.getByText(/^[\d,]+ of [\d,]+$/).allTextContents()).toEqual(before);
  await billing.getByText('Recent simulated events').click();
  await expect(billing.getByText(/Subscription ended$/)).not.toHaveCount(0);
  expect(await fitsWidth(page)).toBe(true);
  expect(outside).toEqual([]);
});

test('the last admin is protected, and changing a password ends other sessions', async ({ page, browser }, info) => {
  test.skip(info.project.name !== 'desktop', 'Changes the shared admin password');
  const context = await browser.newContext({ baseURL: 'http://localhost:3002' });
  const elsewhere = await context.newPage();
  await signIn(elsewhere, admin);
  await expect(button(elsewhere, 'Members')).toBeVisible();
  await signIn(page, admin);
  await button(page, 'Members').click();
  const dialog = page.getByRole('dialog', { name: 'Workspace members' });
  await dialog.getByLabel(`Role of ${admin}`).selectOption('reader');
  await expect(dialog.getByRole('alert')).toContainText('at least one active admin');
  await dialog.getByLabel('Workspace name').fill('Research team');
  await button(page, 'Rename').click();
  await expect(page.getByRole('option', { name: 'Research team' })).toHaveCount(1);

  for (const [from, to] of [[password, replacement], [replacement, password]]) {
    await button(page, 'Account').click();
    await page.getByLabel('Current password').fill(from);
    await choosePassword(page, to, 'Change password');
    await expect(page.getByRole('status').filter({ hasText: 'Password changed.' })).toBeVisible();
    await button(page, 'Close').click();
  }
  await button(elsewhere, 'Load Sample Document').click();
  await expect(elsewhere.getByRole('status').filter({ hasText: 'Your session ended' })).toBeVisible();
  await context.close();
});
