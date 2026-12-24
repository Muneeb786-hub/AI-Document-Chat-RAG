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

/**
 * The passages of an answer that consists only of quotations, so they can be shown as text instead of code blocks.
 * Null when anything differs from the answer itself; the answer is then shown exactly as it was written.
 */
export function quotedPassages(message: ChatMessage): Citation[] | null {
  const { citations = [], content } = message;
  if (!citations.length || message.error || message.isStreaming) return null;
  return citations.every(citation => citation.kind === 'quoted_excerpt' && content.includes(citation.snippet)) ? citations : null;
}
