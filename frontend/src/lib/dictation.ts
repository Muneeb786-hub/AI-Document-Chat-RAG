/**
 * The question while someone dictates. Each speech event repeats everything heard so far, so the words
 * replace the previous version and follow only what was there before dictation began.
 */
export function withDictation(before: string, results: ArrayLike<ArrayLike<{ transcript: string }>>): string {
  const heard = Array.from(results, result => result[0].transcript).join('');
  return `${before.trimEnd()} ${heard.trim()}`.trim();
}
