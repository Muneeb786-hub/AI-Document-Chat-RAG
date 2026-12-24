"use client";
import { useEffect, useState } from 'react';
import { compareDocumentsApi, type DocumentCompareResult } from '@/lib/api';
import { type DocumentItem } from '@/types/document';
import { ModalFrame } from '@/components/common/ModalFrame';

export function ComparisonPanel({ documents, scoreThreshold, onClose }: {documents:DocumentItem[]; scoreThreshold:number; onClose:()=>void}) {
  const [result,setResult] = useState<DocumentCompareResult | null>(null);
  const [topic,setTopic] = useState('Key findings, methodology, and performance metrics');
  const [revision,setRevision] = useState(0);
  const [requestedTopic,setRequestedTopic] = useState(topic);
  const [error,setError] = useState('');
  const scope = documents.map(document => document.id).join(',');
  useEffect(() => {
    let active = true;
    compareDocumentsApi(scope.split(','),requestedTopic,scoreThreshold).then(data => {
      if (active) setResult(data);
    }).catch(error => { if (active) setError(error instanceof Error ? error.message : 'Comparison failed.'); });
    return () => { active = false; };
  }, [scope,requestedTopic,scoreThreshold,revision]);
  return <ModalFrame label="Compare document evidence" onClose={onClose} className="w-[70rem] p-4 space-y-4">
    <div className="flex justify-between gap-3"><h2 className="font-semibold">Compare document evidence</h2><button onClick={onClose} aria-label="Close comparison" className="min-h-8 min-w-8">✕</button></div>
    <p className="text-sm text-slate-400">Retrieved excerpts, not inferred metric differences. Missing evidence is shown explicitly. The similarity threshold in Settings applies here too. Identically named files remain separate.</p>
    <form onSubmit={event=>{event.preventDefault();if(!topic.trim() || (!result && !error)) return;setResult(null);setError('');setRequestedTopic(topic.trim());setRevision(value=>value+1);}} className="flex flex-wrap gap-2">
      <label className="flex-1 min-w-40 text-sm">Comparison topic<input value={topic} onChange={event=>setTopic(event.target.value)} maxLength={1500} required className="block w-full bg-slate-900 border border-slate-700 rounded p-2" /></label>
      <button type="submit" disabled={!topic.trim() || (!result && !error)} className="self-end p-2 border rounded disabled:opacity-50">Retrieve evidence</button>
    </form>
    {error ? <p role="alert" className="text-red-300">{error}</p> : !result ? <p role="status">Retrieving comparison evidence…</p> : <div role="region" aria-label="Comparison table" tabIndex={0} className="max-w-full overflow-x-auto">
      <table className="w-full text-sm border-collapse"><caption className="sr-only">Source passages by document</caption><thead><tr><th scope="col" className="p-3 text-left">Aspect</th>{documents.map(document => <th scope="col" key={document.id} className="p-3 text-left min-w-52">{document.original_filename}<span className="block text-xs text-slate-400">{document.id}</span></th>)}</tr></thead>
        <tbody>{result.comparison_matrix.map(row => <tr key={row.aspect}><th scope="row" className="p-3 text-left align-top">{row.aspect}</th>{documents.map(document => <td key={document.id} className="p-3 align-top border border-slate-800 whitespace-pre-wrap break-words">{row.document_details[document.id] || 'No matching evidence was retrieved.'}{result.matrix_sources.filter(source => source.doc_id === document.id).map(source => <p key={source.id} className="mt-2 text-xs text-cyan-300">{source.label} · Page {source.page_number} · Extracted-page characters {source.char_start}–{source.char_end}</p>)}</td>)}</tr>)}</tbody>
      </table>
    </div>}
  </ModalFrame>;
}
