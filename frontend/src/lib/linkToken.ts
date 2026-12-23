import { useSyncExternalStore } from 'react';

let token = '';

/** Take the one-time token out of the address, so it does not stay in the address bar or history. */
export function takeLinkToken(): string {
  if (window.location.hash.startsWith('#token=')) {
    token = decodeURIComponent(window.location.hash.slice('#token='.length));
    window.history.replaceState(null, '', window.location.pathname);
  }
  return token;
}
function subscribe(callback: () => void) {
  window.addEventListener('hashchange', callback);
  return () => window.removeEventListener('hashchange', callback);
}
/** null while the page is still loading, '' when the link has no token. */
export function useLinkToken(): string | null {
  return useSyncExternalStore<string | null>(subscribe, takeLinkToken, () => null);
}
