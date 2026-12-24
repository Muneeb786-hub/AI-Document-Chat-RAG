'use client';

import React, { useEffect, useRef, useState } from 'react';
import {
  FileText,
  Trash2,
  Eye,
  CheckSquare,
  Square,
  Search,
  Layers,
  FileCheck2,
  Calendar,
  Scale,
  ArrowRight,
} from 'lucide-react';
import { DocumentItem } from '@/types/document';
import { ModalFrame } from '@/components/common/ModalFrame';
import type { ListState } from '@/hooks/useDocuments';
import { MAX_COMPARED_DOCUMENTS, MAX_SELECTED_DOCUMENTS } from '@/lib/selection';
import { formatBytes, formatTimeAgo } from '@/lib/utils';

interface DocumentListProps {
  documents: DocumentItem[];
  listState: ListState;
  selectedDocIds: string[];
  selectionNotice: string | null;
  activePreviewDoc: DocumentItem | null;
  onToggleSelect: (id: string) => void;
  onSelectAll: () => void;
  onClearAll: () => void;
  onSelectPreview: (doc: DocumentItem) => void;
  onDelete: (id: string) => Promise<void>;
  onRetry: (id: string) => Promise<void>;
  onCompareSelected?: () => void;
  canWrite?: boolean;
}

export function DocumentList({
  documents,
  listState,
  selectedDocIds,
  selectionNotice,
  activePreviewDoc,
  onToggleSelect,
  onSelectAll,
  onClearAll,
  onSelectPreview,
  onDelete,
  onRetry,
  onCompareSelected,
  canWrite = true,
}: DocumentListProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [confirmingId, setConfirmingId] = useState<string | null>(null);

  // Closes by itself if the document disappears, or stops being deletable, while the question is open.
  const confirming = documents.find((doc) => doc.id === confirmingId && doc.can_delete !== false && doc.status !== 'deleting');
  const heading = useRef<HTMLHeadingElement>(null);
  const deleted = useRef<string | null>(null);
  useEffect(() => {
    // The button that had the focus goes away with its document, so keyboard users continue from the list.
    if (!deleted.current || documents.some((doc) => doc.id === deleted.current)) return;
    deleted.current = null;
    if (document.activeElement === document.body) heading.current?.focus();
  }, [documents]);

  const selectionFull = selectedDocIds.length >= MAX_SELECTED_DOCUMENTS;
  const tooManyToCompare = selectedDocIds.length > MAX_COMPARED_DOCUMENTS;

  const filteredDocs = documents.filter((doc) =>
    (doc.original_filename || doc.filename).toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div className="flex flex-col h-full space-y-3">
      {/* Header & Controls */}
      <div className="flex items-center justify-between">
        <div className="flex items-center space-x-2">
          <Layers className="w-4 h-4 text-indigo-400" />
          <h2 ref={heading} tabIndex={-1} className="text-xs font-bold text-slate-200 uppercase tracking-wider">
            Document Corpus ({documents.length})
          </h2>
        </div>

        {documents.length > 0 && (
          <div className="flex items-center space-x-2 text-[11px]">
            <button
              onClick={onSelectAll}
              className="text-indigo-400 hover:text-indigo-300 font-medium transition-colors"
            >
              Select All
            </button>
            <span className="text-slate-700">•</span>
            <button
              onClick={onClearAll}
              className="text-slate-400 hover:text-slate-200 font-medium transition-colors"
            >
              Clear
            </button>
          </div>
        )}
      </div>

      {documents.length > 0 && (
        <p className="text-[11px] text-slate-400">{selectedDocIds.length} of {MAX_SELECTED_DOCUMENTS} selected</p>
      )}
      {/* Kept mounted so screen readers announce changes. */}
      <p role="status" className={selectionNotice ? 'text-xs text-amber-200' : 'sr-only'}>{selectionNotice}</p>

      {/* Multi-Document Compare Action Banner */}
      {selectedDocIds.length >= 2 && onCompareSelected && (
        <button
          type="button"
          onClick={onCompareSelected}
          disabled={tooManyToCompare}
          aria-describedby={tooManyToCompare ? 'compare-limit' : undefined}
          className="disabled:opacity-50 disabled:pointer-events-none w-full flex items-center justify-between px-3 py-2 bg-gradient-to-r from-cyan-950/50 via-indigo-950/50 to-slate-900/80 hover:from-cyan-900/70 hover:to-indigo-900/70 border border-cyan-500/40 rounded-xl text-xs font-semibold text-cyan-300 hover:text-white transition-all shadow-sm group"
        >
          <div className="flex items-center space-x-2">
            <Scale className="w-3.5 h-3.5 text-cyan-400 group-hover:scale-110 transition-transform" />
            <span>Compare Selected ({selectedDocIds.length})</span>
          </div>
          <ArrowRight className="w-3.5 h-3.5 text-cyan-400 group-hover:translate-x-0.5 transition-transform" />
        </button>
      )}

      {tooManyToCompare && onCompareSelected && (
        <p id="compare-limit" className="text-[11px] text-slate-400">
          Compare supports up to {MAX_COMPARED_DOCUMENTS} documents. Deselect {selectedDocIds.length - MAX_COMPARED_DOCUMENTS} to compare.
        </p>
      )}

      {/* Search Bar */}
      {documents.length > 3 && (
        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Search documents..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-slate-900/60 border border-slate-800 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition-all"
          />
        </div>
      )}

      {/* Document Items List */}
      <div className="flex-1 overflow-y-auto space-y-2 pr-1 custom-scrollbar">
        {filteredDocs.length === 0 ? (
          <div className="text-center py-8 px-4 border border-dashed border-slate-800/80 rounded-xl bg-slate-900/20">
            <FileText className="w-8 h-8 text-slate-600 mx-auto mb-2 opacity-50" />
            {documents.length > 0 ? <p className="text-xs text-slate-400">No document name matches your search.</p>
              : listState !== 'ready' ? <p role="status" className="text-xs text-slate-400">{listState === 'loading' ? 'Loading documents…' : 'Documents could not be loaded. Reload the page to try again.'}</p> : <>
                <p className="text-xs font-medium text-slate-400">No documents yet</p>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  {canWrite ? 'Upload a searchable PDF to start asking questions.' : 'Ask an editor or admin to add documents.'}
                </p>
              </>}
          </div>
        ) : (
          filteredDocs.map((doc) => {
            const isSelected = selectedDocIds.includes(doc.id);
            // aria-disabled, not disabled: clicking still explains the limit.
            const blockedByLimit = selectionFull && !isSelected && doc.searchable !== false;
            const isPreviewing = activePreviewDoc?.id === doc.id;

            return (
              <div
                key={doc.id}
                className={`group relative rounded-xl border p-3 transition-all duration-200 ${
                  isSelected
                    ? 'bg-slate-900/90 border-indigo-500/40 shadow-sm shadow-indigo-500/10'
                    : 'bg-slate-900/40 border-slate-800 hover:border-slate-700'
                } ${isPreviewing ? 'ring-1 ring-cyan-500/50' : ''}`}
              >
                <div className="flex items-start justify-between space-x-2">
                  {/* Selection Checkbox & Filename */}
                  <div
                    onClick={() => onToggleSelect(doc.id)}
                    className="flex items-start space-x-2.5 cursor-pointer flex-1 min-w-0"
                  >
                    <button
                      type="button"
                      className="mt-0.5 text-slate-400 hover:text-indigo-400 transition-colors"
                      disabled={doc.searchable === false}
                      aria-pressed={isSelected}
                      aria-disabled={blockedByLimit || undefined}
                      title={isSelected ? 'Deselect from RAG query' : blockedByLimit ? `Selection limit reached (${MAX_SELECTED_DOCUMENTS})` : 'Include in RAG query'}
                    >
                      {isSelected ? (
                        <CheckSquare className="w-4 h-4 text-indigo-400" />
                      ) : (
                        <Square className="w-4 h-4 text-slate-600" />
                      )}
                    </button>

                    <div className="min-w-0 flex-1">
                      <p
                        className={`text-xs font-semibold truncate ${
                          isSelected ? 'text-white' : 'text-slate-300'
                        }`}
                      >
                        {doc.original_filename || doc.filename}
                      </p>
                      <p className="text-[10px] text-slate-400 mt-1">
                        {doc.page_count} {doc.page_count === 1 ? 'page' : 'pages'} · {doc.chunk_count} {doc.chunk_count === 1 ? 'chunk' : 'chunks'} · {formatBytes(doc.file_size_bytes)}
                      </p>
                    </div>
                  </div>

                  {/* Document actions */}
                  <div className="flex items-center space-x-1 opacity-80 group-hover:opacity-100 transition-opacity">
                    <button
                      disabled={doc.status !== "ready"}
                      onClick={() => onSelectPreview(doc)}
                      className={`p-1.5 rounded-lg border text-slate-400 hover:text-cyan-400 hover:bg-cyan-500/10 transition-colors ${
                        isPreviewing
                          ? 'border-cyan-500/40 text-cyan-400 bg-cyan-500/10'
                          : 'border-transparent hover:border-cyan-500/20'
                      }`}
                      title="Inspect Document & Chunks"
                    >
                      <Eye className="w-3.5 h-3.5" />
                    </button>

                    {canWrite && (doc.can_retry || doc.status === 'ready') && <button
                      onClick={() => onRetry(doc.id)}
                      className="p-1.5 rounded-lg text-xs text-amber-300 hover:bg-amber-500/10"
                      title={doc.status === 'ready' ? 'Rebuild Index' : 'Retry Ingestion'}
                    >{doc.status === 'ready' ? 'Rebuild' : 'Retry'}</button>}
                    {doc.can_delete !== false && <button
                      disabled={doc.status === 'processing'}
                      // A deletion that was already confirmed, but did not finish, needs no second question.
                      onClick={() => doc.status === 'deleting' ? onDelete(doc.id) : setConfirmingId(doc.id)}
                      className="p-1.5 rounded-lg border border-transparent hover:border-red-500/20 text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                      title={doc.status === "deleting" ? "Retry Deletion" : "Delete Document"}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>}
                  </div>
                </div>

                {/* Status Indicator */}
                <div className="mt-2 pt-2 border-t border-slate-800/60 flex items-center justify-between text-[10px]">
                  <span className="flex items-center text-slate-400 space-x-1">
                    <Calendar className="w-3 h-3 text-slate-600" />
                    <span>{formatTimeAgo(doc.created_at)}</span>
                  </span>
                  <span className={`flex items-center space-x-1 ${doc.searchable ? "text-emerald-400" : "text-amber-300"}`}>
                    <FileCheck2 className="w-3 h-3" />
                    <span>{doc.status === "ready" ? (doc.searchable ? "Ready" : "Rebuild index") : doc.status}</span>
                  </span>
                </div>
                {doc.error_message && <p className="mt-2 text-xs text-amber-200">{doc.error_message}</p>}
              </div>
            );
          })
        )}
      </div>

      {confirming && (
        <ModalFrame label={`Delete ${confirming.original_filename || confirming.filename}?`} onClose={() => setConfirmingId(null)} initialFocus="[data-keep]" className="w-[28rem] p-5">
          <div className="space-y-4 text-sm">
            <h2 className="font-semibold">Delete this document?</h2>
            <p className="break-words text-slate-300">{confirming.original_filename || confirming.filename}</p>
            <p className="text-slate-400">The file and any saved answers that used it are erased for good.</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" data-keep onClick={() => setConfirmingId(null)} className="rounded-lg border border-slate-700 px-3 py-2 hover:bg-slate-800">Keep</button>
              <button type="button" disabled={confirming.status === 'processing'} onClick={() => { deleted.current = confirming.id; setConfirmingId(null); void onDelete(confirming.id); }} className="rounded-lg bg-red-700 px-3 py-2 hover:bg-red-600 disabled:opacity-50">Yes, delete</button>
            </div>
          </div>
        </ModalFrame>
      )}
    </div>
  );
}
