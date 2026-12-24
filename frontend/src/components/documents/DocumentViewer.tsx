'use client';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ErrorText } from '@/components/accounts/forms';
import { extractStructuredData, fetchDocumentChunks } from '@/lib/api';
import { citationHighlight } from '@/lib/citations';
import { tabIndexForKey } from '@/lib/tabs';
import { formatBytes } from '@/lib/utils';
import { Citation } from '@/types/chat';
import { DocumentItem, DocumentChunk } from '@/types/document';

interface Props { document: DocumentItem | null; activeCitation: Citation | null; scoreThreshold: number; onClose: () => void; screen: boolean; demoMode?: boolean }
const TABS = [['chunks', 'All passages'], ['info', 'File details'], ['json', 'JSON']] as const;

// The parent keys this component by document and citation, to discard old text and extraction results.
export function DocumentViewer({ document, activeCitation, scoreThreshold, onClose, screen, demoMode = false }: Props) {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>('chunks');
  const [advanced, setAdvanced] = useState(false);
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [extracted, setExtracted] = useState<Record<string, unknown> | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [copied, setCopied] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const docId = document?.id;
  const status = document?.status;
  useEffect(() => {
    if (!docId || status !== 'ready') return;
    let active = true;
    fetchDocumentChunks(docId)
      .then(data => { if (active) setChunks(data.chunks); })
      .catch(err => { if (active) setLoadError(err instanceof Error ? err.message : 'Unable to load source text.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [docId, status]);
  // A desktop pane takes the focus; a phone screen is a dialog that places it on the way back.
  useEffect(() => { if (!screen) scroller.current?.focus({ preventScroll: true }); }, [screen]);
  useEffect(() => {
    const box = scroller.current, mark = box?.querySelector('mark');
    if (!box || !mark) return;
    const top = mark.getBoundingClientRect().top - box.getBoundingClientRect().top;
    if (top > box.clientHeight / 2) box.scrollTop += top - 80;
  }, [chunks]);

  const citation = document && activeCitation?.doc_id === document.id ? activeCitation : null;
  const title = citation ? `Source ${citation.label ?? ''}`.trim() : 'Source text';
  const bar = (
    <div className="bar">
      {screen ? <><button type="button" data-back onClick={onClose} className="btn"><ChevronLeft aria-hidden className="icon" />Conversation</button><h2>{title}</h2></>
        : <><h2>{title}</h2><span className="gap" /><button type="button" onClick={onClose} aria-label="Close source" className="btn font-normal">Close</button></>}
    </div>
  );
  if (!document) return <>{bar}<div ref={scroller} tabIndex={-1} className="scroll"><p className="src-body muted">This document is no longer available.</p></div></>;
  if (document.status !== 'ready') return <>{bar}<div ref={scroller} tabIndex={-1} className="scroll"><div className="src-body">
    <h3>{document.original_filename}</h3><p className="small warn mt-2">{document.error_message || 'The source text can be read once the document is indexed.'}</p></div></div></>;

  const quoted = chunks.find(chunk => citationHighlight(chunk, citation));
  const passages = quoted ? [quoted] : citation ? chunks.filter(chunk => chunk.page_number === citation.page_number) : chunks;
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

  return <>
    {bar}
    <div ref={scroller} className="scroll" tabIndex={0} role="region" aria-label="Source text" aria-busy={loading}><div className="src-body">
      <h3>{document.original_filename}</h3>
      <p className="small muted">{citation ? `Page ${citation.page_number} of ${document.page_count}` : `${document.page_count} ${document.page_count === 1 ? 'page' : 'pages'}`}</p>
      <ErrorText>{loadError}</ErrorText>
      {loading && <p role="status" className="small muted mt-4">Loading source text…</p>}
      {!loading && !loadError && <>
        {citation && !quoted && <p role="alert" className="small warn mt-4">This reference does not match the current source index. Ask the question again to refresh its references.</p>}
        {passages.length === 0 && <p className="small muted mt-4">No indexed source text is available.</p>}
        {passages.map((chunk, index) => {
          const parts = citationHighlight(chunk, citation);
          return parts ? <p key={chunk.chunk_id} className="src">{parts.before}<mark>{parts.match}</mark>{parts.after}</p> : (
            <div key={chunk.chunk_id}>
              {!citation && chunk.page_number !== passages[index - 1]?.page_number && <h4 className="small muted mt-6">Page {chunk.page_number}</h4>}
              <p className="src plain">{chunk.content}</p>
            </div>
          );
        })}
        <p className="tiny muted mt-6">This is the text extracted from the PDF, not a picture of the page.{passages.length > 1 && ' Neighbouring passages can repeat text.'}</p>
      </>}
      <details className="advanced" open={advanced} onToggle={event => setAdvanced(event.currentTarget.open)}>
        <summary><ChevronRight aria-hidden className="icon" />Advanced</summary>
        <div className="tabs" role="tablist" aria-label="Advanced source details">
          {TABS.map(([value, label], position) => <button key={value} type="button" role="tab" id={`source-tab-${value}`} aria-controls="source-panel" tabIndex={tab === value ? 0 : -1} aria-selected={tab === value} onClick={() => setTab(value)} onKeyDown={event => {
            const index = tabIndexForKey(event.key, position, TABS.length);
            if (index === null) return;
            event.preventDefault();
            setTab(TABS[index][0]);
            event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[index]?.focus();
          }}>{label}</button>)}
        </div>
        <div role="tabpanel" id="source-panel" aria-labelledby={`source-tab-${tab}`} tabIndex={0} aria-busy={extracting} className="panel">
          <ErrorText>{error}</ErrorText>
          {/* A closed section holds no hidden copy of the source text. */}
          {advanced && tab === 'chunks' && <>
            {citation?.char_start !== undefined && <p>Quoted characters {citation.char_start} to {citation.char_end}</p>}
            <p className="muted">{chunks.length} indexed {chunks.length === 1 ? 'passage' : 'passages'}. Neighbouring passages can repeat text.</p>
            {chunks.map(chunk => <article key={chunk.chunk_id}>
              <h4 className="font-medium">Page {chunk.page_number}, passage {chunk.chunk_index + 1}</h4>
              <p className="tiny muted">{chunk.chunking_version === 'page-spans-v2' ? `Characters ${chunk.char_start} to ${chunk.char_end} (end exclusive)` : 'Legacy source offsets. Rebuild the index for exact references.'}</p>
              <p className="whitespace-pre-line name mt-1">{chunk.content}</p>
            </article>)}
          </>}
          {advanced && tab === 'info' && <dl><dt>Size</dt><dd>{formatBytes(document.file_size_bytes)}</dd><dt>Pages</dt><dd>{document.page_count}</dd><dt>Status</dt><dd>{document.searchable === false ? 'Needs a new index' : 'Ready'}</dd><dt>Added</dt><dd>{new Date(document.created_at).toLocaleString()}</dd><dt>Summary</dt><dd>{document.summary || 'No summary available.'}</dd></dl>}
          {advanced && tab === 'json' && <>
            <p className="muted">{demoMode ? 'AI extraction is available in live mode. This is document metadata only.' : 'Extracted values follow a fixed format but are not verified. Check each one against the original document.'}</p>
            <div className="actions">
              {!demoMode && <button type="button" onClick={() => void extract()} disabled={extracting} className="btn line">{extracting ? 'Extracting…' : 'Extract JSON'}</button>}
              <button type="button" onClick={() => void copy()} className="btn line">{copied ? 'Copied' : 'Copy JSON'}</button>
            </div>
            <pre>{JSON.stringify(json, null, 2)}</pre>
          </>}
        </div>
      </details>
    </div></div>
  </>;
}
