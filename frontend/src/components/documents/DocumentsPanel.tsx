'use client';
import { Ellipsis, LoaderCircle, Search } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ErrorText } from '@/components/accounts/forms';
import { FileName } from '@/components/common/FileName';
import { Menu, type MenuItem } from '@/components/common/Menu';
import { DialogHead, ModalFrame } from '@/components/common/ModalFrame';
import type { useDocuments } from '@/hooks/useDocuments';
import { MAX_COMPARED_DOCUMENTS, MAX_SELECTED_DOCUMENTS } from '@/lib/selection';
import { formatBytes } from '@/lib/utils';
import type { DocumentItem } from '@/types/document';
import { AddPdfs } from './AddPdfs';

export interface DocumentsPanelProps {
  library: ReturnType<typeof useDocuments>;
  /** The workspace picker, or what kind of storage a token opened. */
  place: ReactNode;
  canWrite: boolean;
  problem: string | null;
  onDismissProblem: () => void;
  onFiles: (files: File[]) => void;
  onLoadSample?: () => Promise<void>;
  onView: (document: DocumentItem) => void;
  onCompare: () => void;
}

const nameOf = (document: DocumentItem) => document.original_filename || document.filename;
const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? '' : 's'}`;

function Status({ document, id }: { document: DocumentItem; id: string }) {
  const [text, tone] = document.status === 'processing' ? ['Indexing…', 'muted']
    : document.status === 'deleting' ? ['Being deleted…', 'warn']
    : document.status === 'error' ? ['Not indexed', 'bad']
    : document.searchable === false ? ['Needs a new index', 'warn'] : [plural(document.page_count, 'page'), 'muted'];
  return <span id={id} className={`tiny ${tone}`}>{text}{document.error_message && `. ${document.error_message}`}</span>;
}

export function DocumentsPanel({ library, place, canWrite, problem, onDismissProblem, onFiles, onLoadSample, onView, onCompare }: DocumentsPanelProps) {
  const { documents, listState, selectedDocIds, selectionNotice, uploadingFiles } = library;
  const [query, setQuery] = useState('');
  const [dropping, setDropping] = useState(false);
  const [loadingSample, setLoadingSample] = useState(false);
  const [confirmingId, setConfirmingId] = useState<string | null>(null);

  // Closes by itself if the document disappears, or stops being deletable, while the question is open.
  const confirming = documents.find(document => document.id === confirmingId && document.can_delete !== false && document.status !== 'deleting');
  const heading = useRef<HTMLHeadingElement>(null);
  const deleted = useRef<string | null>(null);
  useEffect(() => {
    // The button that had the focus goes away with its document, so keyboard users continue from the list.
    if (!deleted.current || documents.some(document => document.id === deleted.current)) return;
    deleted.current = null;
    if (!document.activeElement || document.activeElement === document.body || document.activeElement instanceof HTMLDialogElement) heading.current?.focus();
  }, [documents]);

  const shown = documents.filter(document => nameOf(document).toLowerCase().includes(query.toLowerCase()));
  const count = selectedDocIds.length;
  const full = count >= MAX_SELECTED_DOCUMENTS;
  const tooMany = count - MAX_COMPARED_DOCUMENTS;

  const actionsFor = (document: DocumentItem): MenuItem[] => {
    const items: MenuItem[] = [];
    if (document.status === 'ready') items.push({ label: 'View source text', onSelect: () => onView(document) });
    if (canWrite && document.status === 'ready') items.push({ label: 'Rebuild index', onSelect: () => void library.handleRetry(document.id) });
    if (document.can_delete !== false && document.status !== 'processing' && document.status !== 'deleting') {
      if (items.length) items.push('separator');
      items.push({ label: 'Delete', danger: true, onSelect: () => setConfirmingId(document.id) });
    }
    return items;
  };
  /** The one thing that gets a document out of a bad state, shown in its row. */
  const repair = (document: DocumentItem) => {
    // A deletion that was already confirmed, but did not finish, needs no second question.
    if (document.status === 'deleting') return document.can_delete !== false && <button type="button" onClick={() => void library.handleDelete(document.id)} className="btn text">Retry deletion</button>;
    if (!canWrite) return null;
    if (document.status === 'ready' && document.searchable === false) return <button type="button" onClick={() => void library.handleRetry(document.id)} className="btn text">Rebuild index</button>;
    return document.status !== 'ready' && document.can_retry && <button type="button" onClick={() => void library.handleRetry(document.id)} className="btn text">Retry indexing</button>;
  };

  return (
    <div className={`docs ${dropping ? 'drop' : ''}`} {...(canWrite && {
      onDragOver: (event: React.DragEvent) => { event.preventDefault(); setDropping(true); },
      onDragLeave: (event: React.DragEvent) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropping(false); },
      onDrop: (event: React.DragEvent) => {
        event.preventDefault(); setDropping(false);
        const files = Array.from(event.dataTransfer.files);
        if (files.length) onFiles(files);
      },
    })}>
      <div className="docs-top">
        <div className="r">{place}{canWrite && <AddPdfs onFiles={onFiles} aria-describedby="add-help" className="btn" />}</div>
        <h2 ref={heading} tabIndex={-1} className="sr">Documents ({documents.length})</h2>
        {problem && <div className="problem whitespace-pre-line"><ErrorText>{problem}</ErrorText><button type="button" onClick={() => { heading.current?.focus(); onDismissProblem(); }} aria-label="Dismiss message" className="btn text">Dismiss</button></div>}
        {documents.length > 3 && <div className="find"><Search aria-hidden className="icon" />
          <input type="search" aria-label="Filter documents by name" placeholder="Filter documents" value={query} onChange={event => setQuery(event.target.value)} /></div>}
        {documents.length > 0 && <div className="r count"><span>{count} of {documents.length} selected</span>
          <span className="acts"><button type="button" onClick={library.selectAllDocuments} className="btn text">Select all</button><button type="button" onClick={library.clearDocumentSelection} className="btn text">Clear</button></span></div>}
        {/* The limit matters only to a library that is larger than it. */}
        {documents.length > MAX_SELECTED_DOCUMENTS && !selectionNotice && <p className="tiny muted">You can ask about up to {MAX_SELECTED_DOCUMENTS} at a time.</p>}
        {/* Kept mounted so screen readers announce changes. */}
        <p role="status" className={selectionNotice ? 'tiny warn name' : 'sr'}>{selectionNotice}</p>
      </div>
      <div className="scroll">
        {uploadingFiles.length > 0 && <ul aria-label="Being added">{uploadingFiles.map((file, index) => (
          <li key={file.id} className="doc"><div className="adding" title={file.filename}>
            <LoaderCircle aria-hidden className={`icon ${index === 0 ? 'busy' : ''}`} />
            <div className="txt"><FileName>{file.filename}</FileName><span role="status" className="tiny muted">{index === 0 ? 'Uploading and indexing…' : 'Waiting…'}</span></div>
          </div></li>
        ))}</ul>}
        <ul aria-label="Documents">
          {shown.map(document => {
            const name = nameOf(document), selected = selectedDocIds.includes(document.id), items = actionsFor(document), fix = repair(document);
            return (
              <li key={document.id} className="doc">
                <label title={name}>
                  {/* aria-disabled, not disabled: choosing one more still explains the limit. */}
                  <input type="checkbox" aria-label={name} aria-describedby={`status-${document.id}`} checked={selected} disabled={document.searchable === false}
                    aria-disabled={(full && !selected) || undefined} onChange={() => library.toggleDocumentSelection(document.id)} />
                  <span className="txt"><FileName>{name}</FileName><Status document={document} id={`status-${document.id}`} /></span>
                </label>
                {items.length > 0 && <Menu label={`Actions for ${name}`} className="btn sq" items={items}
                  header={<><strong>{name}</strong>{document.page_count > 0 && `${plural(document.page_count, 'page')}, `}{formatBytes(document.file_size_bytes)}. Added {new Date(document.created_at).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}.</>}>
                  <Ellipsis aria-hidden className="icon" /></Menu>}
                {fix && <div className="fix">{fix}</div>}
              </li>
            );
          })}
        </ul>
        {documents.length > 0 && shown.length === 0 && <p role="status" className="note small muted">No document name matches this filter.</p>}
        {documents.length === 0 && uploadingFiles.length === 0 && <p role="status" className="note small muted">{listState === 'loading' ? 'Loading documents…' : listState === 'failed' ? 'Documents could not be loaded. Reload the page to try again.' : 'No documents yet.'}</p>}
        <p id="add-help" className="note tiny muted">
          {canWrite ? <>PDFs with searchable text, up to 25 MB each. Scans need text recognition first. <span className="drop-hint">You can also drop files here. </span></> : 'Editors and admins of this workspace add documents.'}
          {onLoadSample && <button type="button" disabled={loadingSample} onClick={() => { setLoadingSample(true); void onLoadSample().finally(() => setLoadingSample(false)); }} className="btn text tiny">{loadingSample ? 'Adding the sample…' : 'Load the sample paper'}</button>}
        </p>
      </div>
      {count > 1 && <div className="docs-foot">
        <button type="button" onClick={onCompare} disabled={tooMany > 0} aria-describedby={tooMany > 0 ? 'compare-limit' : undefined} className="btn">Compare {count} documents</button>
        {tooMany > 0 && <p id="compare-limit" className="tiny muted mt-1">Compare supports up to {MAX_COMPARED_DOCUMENTS} documents. Deselect {tooMany} to compare.</p>}
      </div>}

      {confirming && (
        <ModalFrame label={`Delete ${nameOf(confirming)}?`} onClose={() => setConfirmingId(null)} initialFocus="[data-keep]" className="d-confirm">
          <DialogHead title="Delete this document?" />
          <div className="dlg-body small">
            <p className="name">{nameOf(confirming)}</p>
            <p className="muted mt-2">The file and any saved answers that used it are erased for good.</p>
          </div>
          <div className="dlg-foot">
            <button type="button" data-keep onClick={() => setConfirmingId(null)} className="btn line">Keep</button>
            <button type="button" disabled={confirming.status === 'processing'} onClick={() => { deleted.current = confirming.id; setConfirmingId(null); void library.handleDelete(confirming.id); }} className="btn danger">Yes, delete</button>
          </div>
        </ModalFrame>
      )}
    </div>
  );
}
