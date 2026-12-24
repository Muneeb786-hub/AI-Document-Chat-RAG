'use client';
import { useState, useRef, useCallback, useEffect } from 'react';
import { ChatMessage, Citation, RAGSettings, DEFAULT_RAG_SETTINGS } from '@/types/chat';
import { questionHeaders, responseError, workspaceFetch, requestReference } from '@/lib/api';
import { splitReferences } from '@/lib/errors';
import { readSSE } from '@/lib/sse';
import { SavedConversation, savedMessages } from '@/lib/conversations';

const welcome = (): ChatMessage => ({
  id: 'welcome', role: 'assistant', timestamp: new Date().toISOString(),
  content: 'Upload and select a PDF to search its contents. Source references identify retrieved passages; verify important answers against the original document.',
});

export function useChatStream(selectedDocIds: string[], settings: RAGSettings = DEFAULT_RAG_SETTINGS, saving = false) {
  const [messages, setMessages] = useState<ChatMessage[]>([welcome()]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  // Set by the first saved answer, or by reopening a conversation.
  const conversationRef = useRef<string | null>(null);
  useEffect(() => () => abortRef.current?.abort(), []);

  const stopStreaming = useCallback(() => { abortRef.current?.abort(); }, []);
  const show = useCallback((conversationId: string | null, shown: ChatMessage[]) => {
    abortRef.current?.abort(); abortRef.current = null; conversationRef.current = conversationId;
    setIsStreaming(false); setMessages([welcome(), ...shown]); setActiveCitation(null);
  }, []);
  const clearChat = useCallback(() => show(null, []), [show]);
  const openConversation = useCallback((conversation: SavedConversation) => show(conversation.id, savedMessages(conversation)), [show]);
  const isOpen = useCallback((id: string) => conversationRef.current === id, []);

  const sendMessage = useCallback(async (prompt: string, exactWording = false) => {
    if (!prompt.trim() || abortRef.current || !selectedDocIds.length) return;
    const controller = new AbortController(); abortRef.current = controller;
    const id = crypto.randomUUID();
    const timestamp = new Date().toISOString();
    const start = performance.now();
    let firstToken: number | undefined;
    let text = '';
    let completed = false;
    let savedId: string | undefined;
    let reference = '';
    const update = (patch: Partial<ChatMessage>) => setMessages(prev => prev.map(msg => msg.id === id ? { ...msg, ...patch } : msg));
    setMessages(prev => [...prev,
      { id: crypto.randomUUID(), role: 'user', content: prompt.trim(), timestamp },
      { id, role: 'assistant', content: '', timestamp, isStreaming: true, citations: [] },
    ]);
    setIsStreaming(true);
    try {
      const response = await workspaceFetch('/api/v1/chat/stream', {
        method: 'POST', headers: questionHeaders(), signal: controller.signal,
        body: JSON.stringify({ query: prompt, document_ids: selectedDocIds, top_k: settings.topK, score_threshold: settings.scoreThreshold, temperature: settings.temperature,
          ...(saving && { conversation_id: conversationRef.current ?? 'new', ...(exactWording && { exact_wording: true }) }) }),
      });
      reference = requestReference(response);
      if (!response.ok) throw await responseError(response);
      if (!response.body) throw new Error('No response stream was received.');
      for await (const data of readSSE(response.body)) {
        if (data === '[DONE]') { completed = true; break; }
        const event = JSON.parse(data);
        if (event.error) throw new Error(event.error.message || 'The response failed.');
        if (typeof event.token === 'string') {
          firstToken ??= performance.now(); text += event.token; update({ content: text });
        }
        if (event.saved && !controller.signal.aborted) { conversationRef.current = event.saved.conversation_id; savedId = event.saved.turn_id; }
        if (typeof event.searched_for === 'string') update({ searchedFor: event.searched_for, typedQuestion: prompt });
        if (event.follow_up_failed) update({ followUpFailed: true });
        if (Array.isArray(event.citations)) update({ citations: event.citations });
      }
      if (!completed) throw new Error('The response was interrupted. Please retry.');
      update({ ...(savedId && { id: savedId }), isStreaming: false, feedbackDocumentIds:[...selectedDocIds], metrics: { scoreThreshold: settings.scoreThreshold, durationMs: Math.round(performance.now() - start), ...(firstToken === undefined ? {} : { timeToFirstTokenMs: Math.round(firstToken - start) }) } });
    } catch (err) {
      const stopped = controller.signal.aborted;
      const message = err instanceof Error ? err.message : 'The request failed.';
      const { message: detail, references } = splitReferences(stopped ? 'Response stopped.' : message + (reference && !message.endsWith(reference) ? reference : ''));
      update({ content: text ? `${text}\n\n**${detail}**` : detail, isStreaming: false, error: !stopped, references, citations: [], metrics: undefined });
    } finally {
      if (abortRef.current === controller) { abortRef.current = null; setIsStreaming(false); }
    }
  }, [selectedDocIds, settings.topK, settings.scoreThreshold, settings.temperature, saving]);
  return { messages, isStreaming, activeCitation, setActiveCitation, sendMessage, stopStreaming, clearChat, openConversation, isOpen };
}
