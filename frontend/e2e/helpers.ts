import type { Page } from '@playwright/test';

export const button = (page: Page, name: string | RegExp) => page.getByRole('button', { name, exact: true });

/** Below 1024px, Documents, Source and the main menu replace the desktop columns and header buttons. */
export const narrow = (page: Page) => page.viewportSize()!.width < 1024;
export async function openDocuments(page: Page) {
  if (narrow(page)) await page.locator('header').getByRole('button', { name: /^Documents/ }).click();
}
export async function closeDocuments(page: Page) {
  if (narrow(page)) await button(page, 'Conversation').click();
}
/** The control that opens a page-level action: its own button on a desktop, the menu elsewhere. */
export const opener = (page: Page, name: string) => button(page, narrow(page) ? 'Menu' : name);
export async function openAction(page: Page, name: 'Settings' | 'Conversations') {
  await opener(page, name).click();
  if (narrow(page)) await page.getByRole('menuitem', { name, exact: true }).click();
}
/** On a phone, Settings lists its sections first. */
export async function openSettings(page: Page, section: string) {
  await openAction(page, 'Settings');
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('button', { name: section, exact: true }).click();
}
export const closeSettings = (page: Page) => button(page, 'Close settings').click();
export async function documentAction(page: Page, document: string, action: string) {
  await button(page, `Actions for ${document}`).first().click();
  await page.getByRole('menuitem', { name: action, exact: true }).click();
}
export const fitsWidth = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
