"use client";
import { useEffect, useState } from 'react';
import { ErrorText, Field } from '@/components/accounts/forms';
import { DialogHead, ModalFrame } from '@/components/common/ModalFrame';
import { compareDocumentsApi, type DocumentCompareResult } from '@/lib/api';
import { type DocumentItem } from '@/types/document';

export function ComparisonPanel({ documents, scoreThreshold, onClose }: { documents: DocumentItem[]; scoreThreshold: number; onClose: () => void }) {
  const [result, setResult] = useState<DocumentCompareResult | null>(null);
  const [topic, setTopic] = useState('Key findings, methodology, and performance metrics');
  const [revision, setRevision] = useState(0);
  const [requestedTopic, setRequestedTopic] = useState(topic);
  const [error, setError] = useState('');
  const scope = documents.map(document => document.id).join(',');
  const names = documents.map(document => document.original_filename);
  const settled = Boolean(result || error);
  useEffect(() => {
    let active = true;
    compareDocumentsApi(scope.split(','), requestedTopic, scoreThreshold).then(data => {
      if (active) setResult(data);
    }).catch(error => { if (active) setError(error instanceof Error ? error.message : 'Comparison failed.'); });
    return () => { active = false; };
  }, [scope, requestedTopic, scoreThreshold, revision]);
  return (
    <ModalFrame label="Compare documents" onClose={onClose} initialFocus="input" className="d-compare">
      <DialogHead title="Compare documents" closeLabel="Close comparison" onClose={onClose}>Passages quoted from each document. Nothing is inferred. The minimum match in Settings applies here too.</DialogHead>
      <div className="dlg-body" tabIndex={0} role="region" aria-label="Comparison">
        <form className="form inline two" onSubmit={event => {
          event.preventDefault();
          if (!topic.trim() || !settled) return;
          setResult(null); setError(''); setRequestedTopic(topic.trim()); setRevision(value => value + 1);
        }}>
          <Field label="Topic" value={topic} onChange={event => setTopic(event.target.value)} maxLength={1500} required />
          <button disabled={!topic.trim() || !settled} className="btn primary">Compare</button>
        </form>
        {error ? <div className="mt-4"><ErrorText>{error}</ErrorText></div> : !result ? <p role="status" className="small muted mt-4">Finding passages…</p> : (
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
