/**
 * Splits a name into a start that may be shortened and an ending that always shows, because versions and annexes
 * differ at the end. It breaks between words when the last words are short enough.
 */
export function splitName(name: string): [string, string] {
  const characters = Array.from(name);
  const gap = characters.findIndex((character, index) => /[\s_）)]/.test(character) && characters.length - index <= 15);
  const at = gap > 0 ? gap + 1 : characters.length - Math.min(12, characters.length >> 1);
  return [characters.slice(0, at).join(''), characters.slice(at).join('')];
}
