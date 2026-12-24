/** The server's request ID, as `responseError` in api.ts appends it to a message. */
const REFERENCE = / Reference: ([a-f0-9]{32})\.(?=\n|$)/g;

/** Splits text for the person from the request IDs that help whoever runs the server find the failure in its log. */
export function splitReferences(text: string): { message: string; references: string[] } {
  return { message: text.replace(REFERENCE, ''), references: Array.from(text.matchAll(REFERENCE), match => match[1]) };
}
