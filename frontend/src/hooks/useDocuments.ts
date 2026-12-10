import { useState, useEffect, useCallback } from 'react';
import { DocumentItem } from '@/types/document';
import { fetchDocuments, uploadPdf, deleteDocumentApi, loadSampleDocumentApi } from '@/lib/api';

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [activePreviewDoc, setActivePreviewDoc] = useState<DocumentItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [uploadingFiles, setUploadingFiles] = useState<{ filename: string; progress: number }[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refreshDocuments = useCallback(async () => {
    setIsLoading(true); setError(null);
    try {
      const docs = await fetchDocuments();
      setDocuments(docs);
      setSelectedDocIds(ids => ids.filter(id => docs.some(doc => doc.id === id)));
      setActivePreviewDoc(current => docs.find(doc => doc.id === current?.id) || null);
    } catch (err) { setError(err instanceof Error ? err.message : 'Unable to load documents.'); }
    finally { setIsLoading(false); }
  }, []);

  useEffect(() => {
    let active = true;
    fetchDocuments().then(docs => { if (active) setDocuments(docs); })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Unable to load documents.'); })
      .finally(() => { if (active) setIsLoading(false); });
    return () => { active = false; };
  }, []);

  const addDocument = (doc: DocumentItem) => {
    setDocuments(prev => [doc, ...prev.filter(item => item.id !== doc.id)]);
    setSelectedDocIds(prev => [...new Set([...prev, doc.id])]);
    setActivePreviewDoc(doc);
  };
  const handleUpload = async (file: File) => {
    setError(null);
    // Indeterminate stage only; no invented parsing/indexing progress.
    setUploadingFiles(prev => [...prev, { filename: file.name, progress: 0 }]);
    try { addDocument(await uploadPdf(file)); }
    catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
      throw err;
    } finally { setUploadingFiles(prev => prev.filter(item => item.filename !== file.name)); }
  };
  const handleLoadSample = async () => {
    setIsLoading(true); setError(null);
    try { addDocument(await loadSampleDocumentApi()); }
    catch (err) { setError(err instanceof Error ? err.message : 'Sample loading failed.'); }
    finally { setIsLoading(false); }
  };
  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await deleteDocumentApi(id);
      setDocuments(prev => prev.filter(doc => doc.id !== id));
      setSelectedDocIds(prev => prev.filter(item => item !== id));
      setActivePreviewDoc(prev => prev?.id === id ? null : prev);
    } catch (err) { setError(err instanceof Error ? err.message : 'Deletion failed.'); }
  };
  return {
    documents, selectedDocIds, activePreviewDoc, isLoading, uploadingFiles, error, setActivePreviewDoc,
    toggleDocumentSelection: (id: string) => setSelectedDocIds(prev => prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]),
    selectAllDocuments: () => setSelectedDocIds(documents.map(doc => doc.id)),
    clearDocumentSelection: () => setSelectedDocIds([]),
    handleUpload, handleLoadSample, handleDelete, refreshDocuments,
  };
}
