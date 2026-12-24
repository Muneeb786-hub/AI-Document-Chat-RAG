'use client';
import { useEffect, useState } from 'react';
import { DocumentItem, DocumentChunk } from '@/types/document';
import { Citation } from '@/types/chat';
import { extractStructuredData, fetchDocumentChunks } from '@/lib/api';
import { citationHighlight } from '@/lib/citations';
import { tabIndexForKey } from '@/lib/tabs';
import { formatBytes } from '@/lib/utils';

interface Props { document: DocumentItem | null; activeCitation: Citation | null; scoreThreshold: number; onClose?: () => void; demoMode?: boolean }

// The parent keys this component by document ID to discard old extraction results.
export function DocumentViewer({ document, activeCitation, scoreThreshold, onClose, demoMode = false }: Props) {
  const [tab, setTab] = useState<'pages' | 'info' | 'chunks' | 'json'>('pages');
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [extracted, setExtracted] = useState<Record<string, unknown> | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [copied, setCopied] = useState(false);
  const docId = document?.id;
  const status = document?.status;
  useEffect(() => {
    if (!docId || status !== 'ready') return;
    let active = true;
    fetchDocumentChunks(docId)
      .then(data => { if (active) setChunks(data.chunks); })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Unable to load source text.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [docId, status]);

  if (!document) return <div className="h-full border-l border-slate-800 p-6 text-sm text-slate-400">Select a document to inspect its indexed source text.</div>;
  if (document.status !== 'ready') return <div className="h-full border-l border-slate-800 p-6 text-sm text-amber-200"><p>Document status: {document.status}</p><p>{document.error_message || 'Source inspection is available after ingestion completes.'}</p><button onClick={onClose} className="mt-4 underline">Close inspector</button></div>;
  const selectedPage = activeCitation?.doc_id === document.id ? activeCitation.page_number : null;
  const visibleChunks = selectedPage && tab === 'pages' ? chunks.filter(chunk => chunk.page_number === selectedPage) : chunks;
  const json = extracted || { document_id: document.id, filename: document.original_filename, page_count: document.page_count, chunk_count: document.chunk_count, status: document.status };

  async function extract() {
    if (!docId) return;
    setExtracting(true); setError(null);
    try { setExtracted((await extractStructuredData('Extract core metrics, entities, dates, and conclusions.', [docId], scoreThreshold)).extracted_data); }
    catch (err) { setError(err instanceof Error ? err.message : 'Extraction failed.'); }
    finally { setExtracting(false); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(JSON.stringify(json, null, 2)); setCopied(true); }
    catch { setError('Unable to copy to the clipboard.'); }
  }
  return (
    <div className="h-full flex flex-col border-l border-slate-800 bg-slate-950">
      <div className="p-4 border-b border-slate-800 flex justify-between gap-2">
        <div className="min-w-0"><h2 className="text-sm font-semibold truncate">{document.original_filename}</h2><p className="text-xs text-slate-400">{document.page_count} pages · {document.chunk_count} indexed chunks</p></div>
        <button onClick={onClose} aria-label="Close source inspector">✕</button>
      </div>
      {activeCitation?.doc_id === document.id && <blockquote className="p-4 text-xs text-cyan-200 border-b border-slate-800 max-h-40 overflow-auto shrink-0 break-words">Source {activeCitation.label || "reference"}, page {activeCitation.page_number}: “{activeCitation.truncated_before ? "…" : ""}{activeCitation.snippet}{activeCitation.truncated_after ? "…" : ""}”</blockquote>}
      <div className="flex border-b border-slate-800 text-xs" role="tablist" aria-label="Source inspector">
        {(['pages', 'chunks', 'info', 'json'] as const).map(value => <button key={value} autoFocus={value === 'pages'} role="tab" id={`source-tab-${value}`} aria-controls={`source-panel-${value}`} tabIndex={tab === value ? 0 : -1} aria-selected={tab === value} onKeyDown={event => {
          const tabs = ['pages', 'chunks', 'info', 'json'] as const;
          const index = tabIndexForKey(event.key, tabs.indexOf(value), tabs.length);
          if (index === null) return;
          event.preventDefault();
          setTab(tabs[index]);
          event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[index]?.focus();
        }} onClick={() => setTab(value)} className={`p-3 ${tab === value ? 'text-cyan-300' : 'text-slate-400'}`}>{({ pages: 'Source text', chunks: 'Chunks', info: 'Info', json: 'JSON' })[value]}</button>)}
      </div>
      <div role="tabpanel" id={`source-panel-${tab}`} aria-labelledby={`source-tab-${tab}`} tabIndex={0} aria-busy={loading || extracting} className="min-h-0 flex-1 p-4 overflow-y-auto space-y-4 text-xs break-words">
        {error && <p role="alert" className="text-red-300">{error}</p>}
        {(tab === 'pages' || tab === 'chunks') && <>
          {!loading && activeCitation?.doc_id === document.id && !chunks.some(chunk => citationHighlight(chunk, activeCitation)) && <p role="alert" className="text-amber-200">This reference does not match the current source index. Ask the question again to refresh its references.</p>}
          <p className="text-slate-400">Indexed text excerpts {selectedPage && tab === 'pages' ? `from page ${selectedPage}` : 'from this document'}. Chunk overlap may repeat text. This is not a rendering of the original PDF.</p>
          {loading ? <p>Loading source text…</p> : visibleChunks.length === 0 ? <p>No indexed source text is available.</p> : visibleChunks.map(chunk => {
            const highlighted = citationHighlight(chunk, activeCitation);
            return <article key={chunk.chunk_id} className={`p-3 rounded-lg border space-y-2 ${highlighted ? 'border-cyan-500' : 'border-slate-800'}`}>
              <h3 className="text-cyan-300">Page {chunk.page_number} · Chunk {chunk.chunk_index + 1}</h3>
              <p className="text-slate-400">{chunk.chunking_version === 'page-spans-v2' ? `Extracted-page characters ${chunk.char_start}–${chunk.char_end} (end exclusive)` : 'Legacy source offsets; rebuild the index for exact references.'}</p>
              <p className="whitespace-pre-wrap leading-relaxed">{highlighted ? <>{highlighted.before}<mark className="bg-cyan-300 text-slate-950">{highlighted.match}</mark>{highlighted.after}</> : chunk.content}</p>
            </article>;
          })}
        </>}
        {tab === 'info' && <dl className="space-y-3"><div><dt>File size</dt><dd>{formatBytes(document.file_size_bytes)}</dd></div><div><dt>Status</dt><dd>{document.status}</dd></div><div><dt>Summary</dt><dd>{document.summary || 'No summary available.'}</dd></div></dl>}
        {tab === 'json' && <>
          {!demoMode && <p className="text-amber-200">Structured extraction is schema-validated, not verified field-level evidence. Review every value against the original document.</p>}
          <div className="flex gap-3"><button onClick={extract} disabled={demoMode || extracting} className="text-cyan-300 disabled:opacity-50">{extracting ? 'Extracting…' : 'Extract JSON'}</button><button onClick={copy}>{copied ? 'Copied' : 'Copy JSON'}</button></div>
          {demoMode && <p className="text-amber-200">AI extraction is available in live mode. The JSON below contains document metadata only.</p>}
          <pre className="whitespace-pre-wrap break-words">{JSON.stringify(json, null, 2)}</pre>
        </>}
      </div>
      {(['pages', 'chunks', 'info', 'json'] as const).filter(value => value !== tab).map(value => (
        <div key={value} role="tabpanel" id={`source-panel-${value}`} aria-labelledby={`source-tab-${value}`} hidden />
      ))}
    </div>
  );
}
