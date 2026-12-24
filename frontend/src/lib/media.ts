import { useSyncExternalStore } from 'react';

/** Below this width, Documents and Source are screens of their own. Matches globals.css. */
export const NARROW = '(max-width:1023px)';
/** Below this width, dialogs fill the screen and Settings shows one section at a time. */
export const PHONE = '(max-width:719px)';

export function useMedia(query: string): boolean {
  return useSyncExternalStore(callback => {
    const media = window.matchMedia(query);
    media.addEventListener('change', callback);
    return () => media.removeEventListener('change', callback);
  }, () => window.matchMedia(query).matches, () => false);
}
