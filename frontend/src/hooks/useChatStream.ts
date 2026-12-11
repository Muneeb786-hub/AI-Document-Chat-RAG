'use client';
import { useState, useRef, useCallback, useEffect } from 'react';
import { ChatMessage, Citation, RAGSettings, DEFAULT_RAG_SETTINGS } from '@/types/chat';
import { responseError, workspaceFetch, requestReference } from '@/lib/api';
import { readSSE } from '@/lib/sse';

const welcome = (): ChatMessage => ({
  id: 'welcome', role: 'assistant', timestamp: new Date().toISOString(),
  content: 'Upload and select a PDF to search its contents. Source references identify retrieved passages; verify important answers against the original document.',
});

export function useChatStream(selectedDocIds: string[], settings: RAGSettings = DEFAULT_RAG_SETTINGS) {
  const [messages, setMessages] = useState<ChatMessage[]>([welcome()]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  useEffect(() => () => abortRef.current?.abort(), []);

  const stopStreaming = useCallback(() => { abortRef.current?.abort(); }, []);
  const clearChat = useCallback(() => {
    abortRef.current?.abort(); abortRef.current = null;
    setIsStreaming(false); setMessages([welcome()]); setActiveCitation(null);
  }, []);

  const sendMessage = useCallback(async (prompt: string) => {
    if (!prompt.trim() || abortRef.current || !selectedDocIds.length) return;
    const controller = new AbortController(); abortRef.current = controller;
    const id = crypto.randomUUID();
    const timestamp = new Date().toISOString();
    const start = performance.now();
    let firstToken: number | undefined;
    let text = '';
    let completed = false;
    let reference = '';
    const update = (patch: Partial<ChatMessage>) => setMessages(prev => prev.map(msg => msg.id === id ? { ...msg, ...patch } : msg));
    setMessages(prev => [...prev,
      { id: crypto.randomUUID(), role: 'user', content: prompt.trim(), timestamp },
      { id, role: 'assistant', content: '', timestamp, isStreaming: true, citations: [] },
    ]);
    setIsStreaming(true);
    try {
      const response = await workspaceFetch('/api/v1/chat/stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify({ query: prompt, document_ids: selectedDocIds, top_k: settings.topK, score_threshold: settings.scoreThreshold, temperature: settings.temperature }),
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
        if (Array.isArray(event.citations)) update({ citations: event.citations });
      }
      if (!completed) throw new Error('The response was interrupted. Please retry.');
      update({ isStreaming: false, feedbackDocumentIds:[...selectedDocIds], metrics: { durationMs: Math.round(performance.now() - start), ...(firstToken === undefined ? {} : { timeToFirstTokenMs: Math.round(firstToken - start) }) } });
    } catch (err) {
      const stopped = controller.signal.aborted;
      const message = err instanceof Error ? err.message : 'The request failed.';
      const detail = stopped ? 'Response stopped.' : message + (reference && !message.endsWith(reference) ? reference : '');
      update({ content: text ? `${text}\n\n**${detail}**` : detail, isStreaming: false, error: !stopped, citations: [], metrics: undefined });
    } finally {
      if (abortRef.current === controller) { abortRef.current = null; setIsStreaming(false); }
    }
  }, [selectedDocIds, settings.topK, settings.scoreThreshold, settings.temperature]);
  return { messages, isStreaming, activeCitation, setActiveCitation, sendMessage, stopStreaming, clearChat };
}
