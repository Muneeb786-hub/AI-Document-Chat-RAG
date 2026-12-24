"use client";
import { useEffect, useRef, useState } from 'react';
import { ErrorText, Field } from '@/components/accounts/forms';
import { DialogHead, ModalFrame } from '@/components/common/ModalFrame';
import { compareDocumentsApi, type DocumentCompareResult } from '@/lib/api';
import { type DocumentItem } from '@/types/document';

export function ComparisonPanel({ documents, scoreThreshold, onClose }: { documents: DocumentItem[]; scoreThreshold: number; onClose: () => void }) {
  const [result, setResult] = useState<DocumentCompareResult | null>(null);
  const [topic, setTopic] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const open = useRef(true);
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);
  const names = documents.map(document => document.original_filename);
  // The server also refuses a topic made only of words such as "the" or "how".
  const usable = /[\p{L}\p{N}]/u.test(topic);
  async function compare() {
    if (!usable || busy) return;
    setBusy(true); setResult(null); setError('');
    try {
      const found = await compareDocumentsApi(documents.map(document => document.id), topic.trim(), scoreThreshold);
      if (open.current) setResult(found);
    } catch (error) { if (open.current) setError(error instanceof Error ? error.message : 'Comparison failed.'); }
    finally { if (open.current) setBusy(false); }
  }
  return (
    <ModalFrame label="Compare documents" onClose={onClose} initialFocus="input" className="d-compare">
      <DialogHead title="Compare documents" closeLabel="Close comparison" onClose={onClose}>Passages quoted from each document. Nothing is inferred. The minimum match in Settings applies here too.</DialogHead>
      <div className="dlg-body" tabIndex={0} role="region" aria-label="Comparison">
        <form className="form inline two" onSubmit={event => { event.preventDefault(); void compare(); }}>
          <Field label="Topic" value={topic} onChange={event => setTopic(event.target.value)} maxLength={1500} required placeholder="For example, how long backups are kept" />
          <button disabled={!usable || busy} className="btn primary">Compare</button>
        </form>
        {error ? <div className="mt-4"><ErrorText>{error}</ErrorText></div> : !result ? <p role="status" className="small muted mt-4">{busy ? 'Finding passages…' : 'Enter what you want to compare. The closest passages of each document then appear side by side.'}</p> : (
          <div className={`compare ${documents.length > 3 ? 'stack' : ''}`} style={{ '--n': documents.length } as React.CSSProperties}>
            {documents.map((document, index) => {
              const sources = result.matrix_sources.filter(source => source.doc_id === document.id);
              return (
                <section key={document.id} aria-labelledby={`compared-${index}`}>
                  <h3 id={`compared-${index}`}>{names[index]}</h3>
                  {/* Files can share a name, and then only the ID tells them apart. */}
                  {names.indexOf(names[index]) !== names.lastIndexOf(names[index]) && <p className="tiny muted name">{document.id}</p>}
                  {sources.length === 0 && <p className="muted mt-4">No matching evidence was retrieved.</p>}
                  {sources.map(source => (
                    <article key={source.id}>
                      <blockquote>{source.truncated_before && '…'}{source.snippet}{source.truncated_after && '…'}</blockquote>
                      <p className="tiny muted mt-1">{source.label}, page {source.page_number}{source.char_start !== undefined && `, characters ${source.char_start} to ${source.char_end}`}</p>
                    </article>
                  ))}
                </section>
              );
            })}
          </div>
        )}
      </div>
    </ModalFrame>
  );
}
