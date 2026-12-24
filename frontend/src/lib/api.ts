import { DocumentItem, DocumentChunk } from '@/types/document';
import { Citation } from '@/types/chat';

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
let workspaceToken = '';
let accountsMode = false;
let workspaceId = '';
let sessionEnded: (() => void) | null = null;

// Deliberately memory-only: never put workspace credentials in browser storage or URLs.
export function setWorkspaceToken(token: string): void { workspaceToken = token; }

/** Accounts mode: the browser holds an HttpOnly session cookie that this code cannot read. */
export function enableAccounts(): void { accountsMode = true; workspaceToken = ''; }
export function setActiveWorkspace(id: string): void { workspaceId = id; }
export function onSessionEnded(callback: (() => void) | null): void { sessionEnded = callback; }

export function requestReference(response: Response): string {
  const requestId = response.headers.get('X-Request-ID');
  return requestId && /^[a-f0-9]{32}$/.test(requestId) ? ` Reference: ${requestId}.` : '';
}

export async function responseError(response: Response): Promise<Error> {
  const data = await response.json().catch(() => null);
  const candidate = data?.error?.message ?? data?.detail;
  const message = typeof candidate === 'string' && candidate.trim() ? candidate : `The server could not complete this request (error ${response.status}). Try again.`;
  // Only display the server's bounded correlation format, never arbitrary header contents.
  return new Error(message + requestReference(response));
}

export async function workspaceFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (workspaceToken) headers.set('Authorization', `Bearer ${workspaceToken}`);
  if (accountsMode) {
    headers.set('X-Requested-With', 'document-chat');
    if (workspaceId) headers.set('X-Workspace-ID', workspaceId);
  }
  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers, cache: 'no-store', ...(accountsMode && { credentials: 'include' as const }) }).catch(error => {
    if (init.signal?.aborted) throw error;
    // The browser's own wording, such as "Failed to fetch", explains nothing.
    throw new Error('The server could not be reached. Check your connection and try again.');
  });
  if (accountsMode && response.status === 401 && !/\/auth\/(sign-in|me)$/.test(path)) sessionEnded?.();
  return response;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await workspaceFetch(path, init);
  if (!response.ok) throw await responseError(response);
  return response.json() as Promise<T>;
}

export type Role = 'reader' | 'editor' | 'admin';
export interface WorkspaceSession { mode: 'live' | 'demo'; access: 'shared_workspace' | 'private_corpus' | 'accounts'; owner_id?: string; role?: Role }
/** Which kind of access this server uses. Throws when the server cannot be reached. */
export async function fetchAccessMode(): Promise<'token' | 'accounts'> {
  return (await request<{ access_mode?: string }>('/api/v1/health')).access_mode === 'accounts' ? 'accounts' : 'token';
}
export function fetchWorkspaceSession(): Promise<WorkspaceSession> { return request('/api/v1/session'); }

export interface StructuredExtractionResult {
  query: string; schema_type: string; extracted_data: Record<string, unknown>; citations: Citation[];
}
export interface DocumentCompareResult {
  comparison_topic: string; summary: string;
  comparison_matrix: { aspect: string; document_details: Record<string, string>; key_contrast: string }[];
  documents_analyzed: string[]; citations: Citation[]; matrix_sources: Citation[];
}

export async function checkBackendHealth(): Promise<{ status: string; version?: string }> {
  try { return await request('/api/v1/health'); }
  catch { return { status: 'offline' }; }
}
export async function fetchDocuments(): Promise<DocumentItem[]> {
  return (await request<{ documents: DocumentItem[] }>('/api/v1/documents')).documents;
}
export async function uploadPdf(file: File): Promise<DocumentItem> {
  const body = new FormData(); body.append('file', file);
  return (await request<{ document: DocumentItem }>('/api/v1/documents/upload', { method: 'POST', body })).document;
}
export async function loadSampleDocumentApi(): Promise<DocumentItem> {
  return (await request<{ document: DocumentItem }>('/api/v1/documents/sample', { method: 'POST' })).document;
}
export async function retryDocumentApi(docId: string, force = false): Promise<DocumentItem> {
  return (await request<{ document: DocumentItem }>(`/api/v1/documents/${encodeURIComponent(docId)}/retry${force ? "?force=true" : ""}`, { method: 'POST' })).document;
}
export async function deleteDocumentApi(docId: string): Promise<void> {
  await request(`/api/v1/documents/${encodeURIComponent(docId)}`, { method: 'DELETE' });
}
export function fetchDocumentChunks(docId: string): Promise<{ chunks: DocumentChunk[] }> {
  return request(`/api/v1/documents/${encodeURIComponent(docId)}/chunks`);
}
/** One key for each question asked, so a request that the network repeats is not counted twice. */
export const questionHeaders = () => ({ 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() });
export function extractStructuredData(query: string, documentIds: string[], scoreThreshold: number, topK = 4): Promise<StructuredExtractionResult> {
  return request('/api/v1/chat/extract', {
    method: 'POST', headers: questionHeaders(),
    body: JSON.stringify({ query, document_ids: documentIds, top_k: topK, score_threshold: scoreThreshold, schema_type: 'general_metrics' }),
  });
}
export function compareDocumentsApi(documentIds: string[], topic: string, scoreThreshold: number): Promise<DocumentCompareResult> {
  return request('/api/v1/documents/compare', {
    method: 'POST', headers: questionHeaders(),
    body: JSON.stringify({ document_ids: documentIds, comparison_topic: topic, top_k_per_doc: 3, score_threshold: scoreThreshold }),
  });
}


export interface FeedbackRecord { message_id: string; answer_sha256: string; rating: 'up' | 'down'; document_ids: string[]; verification: 'client_reported' }
export async function saveFeedback(messageId: string, rating: 'up' | 'down' | null, answer: string, documentIds: string[]): Promise<void> {
  const path = `/api/v1/feedback/${encodeURIComponent(messageId)}`;
  if (rating === null) {
    const response = await workspaceFetch(path, { method:'DELETE' });
    if (!response.ok) throw await responseError(response);
    return;
  }
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(answer));
  const answer_sha256 = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2,'0')).join('');
  await request<FeedbackRecord>(path, { method:'PUT', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({ rating, answer_sha256, document_ids:documentIds }) });
}
