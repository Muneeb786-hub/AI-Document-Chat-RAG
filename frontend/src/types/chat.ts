import { DocumentChunk } from './document';

export interface Citation {
  id: string;
  doc_id: string;
  doc_name: string;
  page_number: number;
  snippet: string;
  score?: number;
  label?: string;
  chunk_id?: string;
  char_start?: number;
  char_end?: number;
  chunk_char_start?: number;
  chunk_char_end?: number;
  offset_basis?: 'extracted_page_text';
  kind?: 'retrieved_context' | 'answer_reference' | 'quoted_excerpt';
  truncated_before?: boolean;
  truncated_after?: boolean;
}

export interface GenerationMetrics {
  tokensPerSecond?: number;
  timeToFirstTokenMs?: number;
  /** The minimum match this answer was searched with. */
  scoreThreshold?: number;
  totalTokens?: number;
  durationMs?: number;
  averageConfidence?: number;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: string;
  citations?: Citation[];
  chunks?: DocumentChunk[];
  isStreaming?: boolean;
  error?: boolean;
  /** Request IDs of a failed answer, for whoever runs the server. */
  references?: string[];
  metrics?: GenerationMetrics;
  feedbackDocumentIds?: string[];
  rating?: 'up' | 'down' | null;
  /** The complete question the server searched for, when it differs from the one typed. */
  searchedFor?: string;
  /** The question as typed, to ask again without completing it. */
  typedQuestion?: string;
  followUpFailed?: boolean;
}

export interface RAGSettings {
  topK: number;
  scoreThreshold: number;
  temperature: number;
  searchMode: 'dense' | 'hybrid';
}

export const DEFAULT_RAG_SETTINGS: RAGSettings = {
  topK: 4,
  scoreThreshold: 0.0,
  temperature: 0.2,
  searchMode: 'dense',
};

export interface ChatSession {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  documentIds: string[];
  messages: ChatMessage[];
}

export type StreamEventType = 'token' | 'citations' | 'done' | 'error';

export interface StreamEvent {
  event: StreamEventType;
  data: string | Citation[] | Record<string, unknown>;
}
