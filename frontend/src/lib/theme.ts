import { useSyncExternalStore } from 'react';
import { THEME_KEY } from './themeScript';

export type Theme = 'light' | 'dark';

const current = (): Theme => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
function subscribe(callback: () => void) {
  window.addEventListener('theme-change', callback);
  return () => window.removeEventListener('theme-change', callback);
}
export function setTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  // Storage can be blocked; the choice then lasts until the page is reloaded.
  try { localStorage.setItem(THEME_KEY, theme); } catch { /* nothing to keep it in */ }
  window.dispatchEvent(new Event('theme-change'));
}
export const useTheme = (): Theme => useSyncExternalStore(subscribe, current, () => 'light');
