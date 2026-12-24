import { useState, useEffect, useCallback, useRef } from 'react';
import { DocumentItem } from '@/types/document';
import { fetchDocuments, uploadPdf, deleteDocumentApi, loadSampleDocumentApi, retryDocumentApi } from '@/lib/api';
import type { QueuedUpload } from '@/lib/uploads';
import { EMPTY_SELECTION, pruneSelection, removeFromSelection, selectAdded, selectAll, toggleSelection } from '@/lib/selection';

export type ListState = 'loading' | 'failed' | 'ready';

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selection, setSelection] = useState(EMPTY_SELECTION);
  const [activePreviewDoc, setActivePreviewDoc] = useState<DocumentItem | null>(null);
  const [listState, setListState] = useState<ListState>('loading');
  const [uploadingFiles, setUploadingFiles] = useState<QueuedUpload[]>([]);
  const [error, setError] = useState<string | null>(null);

  const revision = useRef(0);
  const pendingOperations = useRef(new Set<string>());
  const uploadQueue = useRef(Promise.resolve());
  const uploadCount = useRef(0);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  const refreshDocuments = useCallback(async () => {
    const startedAt = revision.current;
    try {
      const docs = await fetchDocuments();
      setListState('ready');
      if (startedAt !== revision.current) return;
      setDocuments(docs);
      setSelection(current => pruneSelection(current, docs));
      setActivePreviewDoc(current => docs.find(doc => doc.id === current?.id) || null);
    } catch (err) { setListState('failed'); setError(err instanceof Error ? err.message : 'Unable to load documents.'); }
  }, []);

  useEffect(() => {
    let active = true;
    const startedAt = revision.current;
    fetchDocuments().then(docs => {
      if (!active) return;
      setListState('ready');
      if (startedAt === revision.current) setDocuments(docs);
    }).catch(err => { if (active) { setListState('failed'); setError(err instanceof Error ? err.message : 'Unable to load documents.'); } });
    return () => { active = false; };
  }, []);

  const hasPending = documents.some(doc => doc.status === 'processing' || doc.status === 'deleting');
  useEffect(() => {
    if (!hasPending) return;
    const timer = setInterval(() => { void refreshDocuments(); }, 2000);
    return () => clearInterval(timer);
  }, [hasPending, refreshDocuments]);

  const addDocument = (doc: DocumentItem) => {
    revision.current += 1;
    setDocuments(prev => [doc, ...prev.filter(item => item.id !== doc.id)]);
    setSelection(current => selectAdded(current, doc));
  };
  /** Sends files one at a time, because the server accepts only a few uploads at once. */
  const handleUpload = (files: File[]) => {
    const batch = files.map(file => ({ id: ++uploadCount.current, filename: file.name, file }));
    setError(null);
    setUploadingFiles(prev => [...prev, ...batch.map(({ id, filename }) => ({ id, filename }))]);
    uploadQueue.current = uploadQueue.current.then(async () => {
      const failures: string[] = [];
      for (const { id, filename, file } of batch) {
        // After a sign-out or a change of workspace, the rest must not reach another workspace.
        if (!active.current) return;
        revision.current += 1;
        try { addDocument(await uploadPdf(file)); }
        catch (err) {
          await refreshDocuments();
          const message = err instanceof Error ? err.message : 'Upload failed.';
          failures.push(files.length > 1 ? `${filename}: ${message}` : message);
          setError(failures.join('\n'));
        } finally { setUploadingFiles(prev => prev.filter(item => item.id !== id)); }
      }
    });
    return uploadQueue.current;
  };
  const handleLoadSample = async () => {
    setError(null);
    try { addDocument(await loadSampleDocumentApi()); }
    catch (err) { await refreshDocuments(); setError(err instanceof Error ? err.message : 'Sample loading failed.'); }
  };
  const handleDelete = async (id: string) => {
    if (pendingOperations.current.has(id)) return;
    pendingOperations.current.add(id);
    revision.current += 1;
    setError(null);
    try {
      await deleteDocumentApi(id);
      revision.current += 1;
      setDocuments(prev => prev.filter(doc => doc.id !== id));
      setSelection(current => removeFromSelection(current, id));
      setActivePreviewDoc(prev => prev?.id === id ? null : prev);
    } catch (err) { await refreshDocuments(); setError(err instanceof Error ? err.message : 'Deletion failed.'); }
    finally { pendingOperations.current.delete(id); }
  };
  const handleRetry = async (id: string) => {
    if (pendingOperations.current.has(id)) return;
    pendingOperations.current.add(id);
    revision.current += 1;
    setError(null);
    try { addDocument(await retryDocumentApi(id, documents.some(doc => doc.id === id && doc.status === 'ready'))); }
    catch (err) { await refreshDocuments(); setError(err instanceof Error ? err.message : 'Ingestion retry failed.'); }
    finally { pendingOperations.current.delete(id); }
  };
  return {
    documents, selectedDocIds: selection.ids, selectionNotice: selection.notice, activePreviewDoc, listState, uploadingFiles, error, setActivePreviewDoc,
    toggleDocumentSelection: (id: string) => {
      if (documents.find(doc => doc.id === id)?.searchable === false) return;
      setSelection(current => toggleSelection(current, id));
    },
    selectAllDocuments: () => setSelection(current => selectAll(current, documents)),
    clearDocumentSelection: () => setSelection(EMPTY_SELECTION),
    clearError: () => setError(null),
    handleUpload, handleLoadSample, handleDelete, handleRetry, refreshDocuments,
  };
}
