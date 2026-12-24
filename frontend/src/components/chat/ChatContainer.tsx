'use client';
import { useEffect, useRef } from 'react';
import { AddPdfs } from '@/components/documents/AddPdfs';
import type { ListState } from '@/hooks/useDocuments';
import { turns } from '@/lib/answers';
import type { ChatMessage, Citation } from '@/types/chat';
import { ChatInput } from './ChatInput';
import { ChatTurn } from './ChatTurn';

interface ChatContainerProps {
  messages: ChatMessage[];
  isStreaming: boolean;
  activeCitation: Citation | null;
  selectedDocCount: number;
  documentCount: number;
  listState: ListState;
  demoMode: boolean;
  canWrite: boolean;
  narrow: boolean;
  onOpenDocuments: () => void;
  onFiles: (files: File[]) => void;
  onSelectAll: () => void;
  onSendMessage: (text: string) => void;
  onAskExactly: (question: string) => void;
  onStopStreaming: () => void;
  onCitationClick: (citation: Citation) => void;
}

const STARTERS = [
  { title: 'Summarize the document', prompt: 'Provide a comprehensive executive summary of the document with key takeaways and conclusions.' },
  { title: 'List figures, dates and percentages', prompt: 'Extract all quantitative metrics, dates, percentages, and performance benchmarks documented in the text.' },
  { title: 'Explain the methods it describes', prompt: 'Detail the underlying architecture, methodology, algorithms, and experimental workflow described in the document.' },
  { title: 'Find limits and open questions', prompt: 'What are the main findings, potential limitations, assumptions, and future directions identified in the document?' },
];

function GettingStarted({ documentCount, listState, canWrite, narrow, onOpenDocuments, onFiles, onSelectAll }: Pick<ChatContainerProps, 'documentCount' | 'listState' | 'canWrite' | 'narrow' | 'onOpenDocuments' | 'onFiles' | 'onSelectAll'>) {
  const [title, text] = documentCount > 0
    ? ['Choose documents to search', 'Answers use only the documents you select. Every passage links to the place it came from.']
    : listState === 'loading' ? ['Loading documents…', '']
    : listState === 'failed' ? ['Documents could not be loaded', 'Reload the page to try again.']
    : canWrite ? ['Add your first document', 'Upload a PDF with searchable text. It is selected for you once it is indexed.']
    : ['No documents yet', 'Ask an editor or admin of this workspace to add documents.'];
  return (
    <section aria-label="Getting started" className="empty">
      <h2>{title}</h2>
      {text && <p className="muted">{text}</p>}
      {documentCount > 0 && <div className="actions">
        <button type="button" onClick={onSelectAll} className="btn primary">Select all documents</button>
        {narrow && <button type="button" onClick={onOpenDocuments} className="btn">Open documents</button>}
      </div>}
      {documentCount === 0 && canWrite && listState === 'ready' && <AddPdfs onFiles={onFiles} className="btn primary">Choose PDFs</AddPdfs>}
    </section>
  );
}

export function ChatContainer({
  messages, isStreaming, activeCitation, selectedDocCount, documentCount, listState, demoMode, canWrite, narrow,
  onOpenDocuments, onFiles, onSelectAll, onSendMessage, onAskExactly, onStopStreaming, onCitationClick,
}: ChatContainerProps) {
  const scroller = useRef<HTMLDivElement>(null);
  const shown = turns(messages);
  const latest = shown[shown.length - 1];
  const latestKey = latest?.key;
  // The newest question goes to the top of the page, so its answer reads from the beginning.
  useEffect(() => {
    const box = scroller.current, turn = box?.querySelector('.turn:last-child');
    if (!box) return;
    if (!latestKey || !turn) { box.scrollTop = 0; return; }
    box.scrollTop += turn.getBoundingClientRect().top - box.getBoundingClientRect().top - (turn.previousElementSibling ? 0 : 28);
  }, [latestKey, isStreaming]);

  const canAsk = !isStreaming && selectedDocCount > 0;
  return <>
    <p role="status" aria-live="polite" aria-atomic="true" className="sr">{isStreaming ? 'Response in progress.' : latest?.answer?.error ? 'Response failed. Review the error message.' : latest?.answer ? 'Response complete. Review the answer and source references.' : 'Ready for a question.'}</p>
    <div ref={scroller} tabIndex={0} role="region" aria-label="Conversation" className="scroll">
      {shown.length > 0 && <div className="talk">
        {shown.map(turn => <ChatTurn key={turn.key} turn={turn} activeCitation={activeCitation} onCitationClick={onCitationClick}
          onAsk={canAsk && turn === latest ? onSendMessage : undefined} onAskExactly={canAsk ? onAskExactly : undefined} />)}
      </div>}
      {shown.length === 0 && selectedDocCount === 0 && (
        <GettingStarted documentCount={documentCount} listState={listState} canWrite={canWrite} narrow={narrow} onOpenDocuments={onOpenDocuments} onFiles={onFiles} onSelectAll={onSelectAll} />
      )}
      {shown.length === 0 && selectedDocCount > 0 && (
        <section aria-label="Ask a question" className="empty">
          {/* Demo mode only quotes passages, so prompts that need a written answer would mislead. */}
          <h2>{demoMode ? 'Ask for a fact in your documents' : 'Ask about your documents'}</h2>
          <p className="muted">{demoMode ? 'The demo finds the closest passages and quotes them word for word. Choose a source to see its passage in context.' : 'Answers quote the documents you selected. Choose a source to see its passage in context.'}</p>
          {!demoMode && <div className="starters">{STARTERS.map(({ title, prompt }) => <button key={title} type="button" title={prompt} onClick={() => onSendMessage(prompt)} className="btn">{title}</button>)}</div>}
        </section>
      )}
    </div>
    <ChatInput onSendMessage={onSendMessage} onStopStreaming={onStopStreaming} isStreaming={isStreaming} selectedDocCount={selectedDocCount} demoMode={demoMode} narrow={narrow} />
  </>;
}
