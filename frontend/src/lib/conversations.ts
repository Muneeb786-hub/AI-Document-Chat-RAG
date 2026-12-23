import type { ChatMessage, Citation } from '@/types/chat';
import { request, responseError, workspaceFetch } from './api';

export interface ConversationSummary { id: string; title: string; created_at: number; updated_at: number }
export interface SavedTurn {
  id: string; question: string; searched_for: string | null; answer: string | null; sources: Citation[];
  selected_documents: string[]; mode: 'live' | 'demo'; created_at: number; rating: 'up' | 'down' | null;
}
export interface SavedConversation extends ConversationSummary { turns: SavedTurn[] }

export const ERASED_ANSWER = 'Answer removed because a source document was deleted.';

/** The saved turns as chat messages. An erased answer has no sources and cannot be rated. */
export function savedMessages(conversation: SavedConversation): ChatMessage[] {
  return conversation.turns.flatMap((turn): ChatMessage[] => {
    const timestamp = new Date(turn.created_at * 1000).toISOString();
    return [
      { id: `${turn.id}-question`, role: 'user', content: turn.question, timestamp },
      turn.answer === null
        ? { id: turn.id, role: 'assistant', content: ERASED_ANSWER, timestamp }
        : { id: turn.id, role: 'assistant', content: turn.answer, timestamp, citations: turn.sources, feedbackDocumentIds: turn.selected_documents, rating: turn.rating,
            ...(turn.searched_for && { searchedFor: turn.searched_for, typedQuestion: turn.question }) },
    ];
  });
}

const path = (id: string) => `/api/v1/conversations/${encodeURIComponent(id)}`;
export const fetchConversations = async () => (await request<{ conversations: ConversationSummary[] }>('/api/v1/conversations')).conversations;
export const fetchConversation = (id: string) => request<SavedConversation>(path(id));
export const renameConversation = (id: string, title: string) =>
  request<{ title: string }>(path(id), { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title }) });
export async function deleteConversation(id: string): Promise<void> {
  const response = await workspaceFetch(path(id), { method: 'DELETE' });
  if (!response.ok) throw await responseError(response);
}
