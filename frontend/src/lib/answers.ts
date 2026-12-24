import type { ChatMessage, Citation } from '@/types/chat';

export interface Turn { key: string; question: ChatMessage | null; answer: ChatMessage | null }

/** Pairs each question with its answer. The welcome message is part of exports but is not a turn. */
export function turns(messages: ChatMessage[]): Turn[] {
  const result: Turn[] = [];
  for (const message of messages) {
    if (message.id === 'welcome') continue;
    const last = result[result.length - 1];
    if (message.role === 'user') result.push({ key: message.id, question: message, answer: null });
    else if (last && !last.answer) last.answer = message;
    else result.push({ key: message.id, question: null, answer: message });
  }
  return result;
}

/** Says the same above every demo answer, with or without passages. Equals DEMO_HEADING in rag_service.py. */
export const DEMO_NOTICE = 'Offline demo. Quotes only, no AI answer.';
// Conversations saved before the notice was shortened still begin with the longer one.
const DEMO_HEADINGS = [DEMO_NOTICE, 'Demo mode — retrieved excerpts only; no AI answer was generated.'].map(text => `**${text}**\n\n`);

/** The text below the notice of a demo answer. Null for any other answer. */
export function demoText(message: ChatMessage): string | null {
  const heading = DEMO_HEADINGS.find(text => message.content.startsWith(text));
  return heading === undefined || message.error ? null : message.content.slice(heading.length);
}

/**
 * The passages of an answer that consists only of quotations, so they can be shown as text instead of code blocks.
 * Null when anything differs from the answer itself; the answer is then shown exactly as it was written.
 */
export function quotedPassages(message: ChatMessage): Citation[] | null {
  const { citations = [], content } = message;
  if (!citations.length || message.error || message.isStreaming) return null;
  return citations.every(citation => citation.kind === 'quoted_excerpt' && content.includes(citation.snippet)) ? citations : null;
}
