export const THEME_KEY = 'document-chat-theme';

/** Runs before the first paint, so a dark page never flashes white, and again when another tab changes the theme. */
export const THEME_SCRIPT = `(()=>{const apply=()=>{let dark=false;try{dark=localStorage.getItem('${THEME_KEY}')==='dark'}catch{}document.documentElement.dataset.theme=dark?'dark':'light';dispatchEvent(new Event('theme-change'))};apply();addEventListener('storage',apply)})()`;
