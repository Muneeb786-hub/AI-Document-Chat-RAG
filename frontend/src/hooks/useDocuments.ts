import { useState, useEffect, useCallback, useRef } from 'react';
import { DocumentItem } from '@/types/document';
import { fetchDocuments, uploadPdf, deleteDocumentApi, loadSampleDocumentApi, retryDocumentApi } from '@/lib/api';

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [activePreviewDoc, setActivePreviewDoc] = useState<DocumentItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [uploadingFiles, setUploadingFiles] = useState<{ filename: string; progress: number }[]>([]);
  const [error, setError] = useState<string | null>(null);

  const revision = useRef(0);
  const pendingOperations = useRef(new Set<string>());

  const refreshDocuments = useCallback(async () => {
    setIsLoading(true);
    const startedAt = revision.current;
    try {
      const docs = await fetchDocuments();
      if (startedAt !== revision.current) return;
      setDocuments(docs);
      setSelectedDocIds(ids => ids.filter(id => docs.some(doc => doc.id === id && doc.searchable !== false)));
      setActivePreviewDoc(current => docs.find(doc => doc.id === current?.id) || null);
    } catch (err) { setError(err instanceof Error ? err.message : 'Unable to load documents.'); }
    finally { setIsLoading(false); }
  }, []);

  useEffect(() => {
    let active = true;
    const startedAt = revision.current;
    fetchDocuments().then(docs => { if (active && startedAt === revision.current) setDocuments(docs); })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Unable to load documents.'); })
      .finally(() => { if (active) setIsLoading(false); });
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
    setSelectedDocIds(prev => [...new Set([...prev, doc.id])]);
    setActivePreviewDoc(doc);
  };
  const handleUpload = async (file: File) => {
    revision.current += 1;
    setError(null);
    // Indeterminate stage only; no invented parsing/indexing progress.
    setUploadingFiles(prev => [...prev, { filename: file.name, progress: 0 }]);
    try { addDocument(await uploadPdf(file)); }
    catch (err) {
      await refreshDocuments();
      setError(err instanceof Error ? err.message : 'Upload failed.');
      throw err;
    } finally { setUploadingFiles(prev => prev.filter(item => item.filename !== file.name)); }
  };
  const handleLoadSample = async () => {
    setIsLoading(true); setError(null);
    try { addDocument(await loadSampleDocumentApi()); }
    catch (err) { await refreshDocuments(); setError(err instanceof Error ? err.message : 'Sample loading failed.'); }
    finally { setIsLoading(false); }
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
      setSelectedDocIds(prev => prev.filter(item => item !== id));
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
    documents, selectedDocIds, activePreviewDoc, isLoading, uploadingFiles, error, setActivePreviewDoc,
    toggleDocumentSelection: (id: string) => {
      if (documents.find(doc => doc.id === id)?.searchable === false) return;
      setSelectedDocIds(prev => prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]);
    },
    selectAllDocuments: () => setSelectedDocIds(documents.filter(doc => doc.searchable !== false).map(doc => doc.id)),
    clearDocumentSelection: () => setSelectedDocIds([]),
    handleUpload, handleLoadSample, handleDelete, handleRetry, refreshDocuments,
  };
}
