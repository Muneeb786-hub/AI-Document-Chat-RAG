'use client';
import { FormEvent, ReactNode, useState } from 'react';
import { fetchWorkspaceSession, setWorkspaceToken, WorkspaceSession } from '@/lib/api';

export function WorkspaceGate({ children }: { children: (session: WorkspaceSession) => ReactNode }) {
  const [session, setSession] = useState<WorkspaceSession | null>(null);
  const [token, setToken] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);

  async function connect(event: FormEvent) {
    event.preventDefault(); setConnecting(true); setError(null);
    setWorkspaceToken(token.trim());
    try { setSession(await fetchWorkspaceSession()); setToken(''); }
    catch (err) { setWorkspaceToken(''); setError(err instanceof Error ? err.message : 'Unable to connect.'); }
    finally { setConnecting(false); }
  }
  function disconnect() { setWorkspaceToken(''); setSession(null); }

  if (!session) return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <form onSubmit={connect} className="w-full max-w-md space-y-4 rounded-2xl border border-slate-800 bg-slate-900 p-6">
        <h1 className="text-xl font-semibold">Open your document workspace</h1>
        <p className="text-sm text-slate-400">Enter the workspace access token provided by your administrator. Use your personal credential when private corpora are enabled. A legacy workspace token shares its corpus.</p>
        <label htmlFor="workspace-token" className="block text-sm">Workspace access token</label>
        <input id="workspace-token" type="password" autoComplete="off" required value={token} onChange={event => setToken(event.target.value)} className="w-full rounded-lg bg-slate-950 border border-slate-700 p-3" />
        {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
        <button disabled={connecting || !token.trim()} className="w-full rounded-lg bg-indigo-600 p-3 disabled:opacity-50">{connecting ? 'Connecting…' : 'Open workspace'}</button>
        <p className="text-xs text-slate-500">The token stays in memory for this tab and is cleared on refresh or disconnect.</p>
      </form>
    </main>
  );
  return (
    <div className="h-screen flex flex-col">
      <div className={`shrink-0 px-4 py-2 text-xs flex flex-wrap items-center justify-between gap-2 ${session.mode === 'demo' ? 'bg-amber-950 text-amber-200' : 'bg-slate-900 text-slate-300'}`}>
        <span>{session.mode === 'demo' ? 'DEMO MODE · Isolated demo storage · Lexical retrieval and excerpts only · No AI generation' : 'LIVE MODE · Verified source quotations · Review original context'}</span>
        <span>{session.access === 'private_corpus' ? 'Private corpus' : 'Legacy shared corpus'}</span>
        <button onClick={disconnect} className="underline shrink-0">Disconnect</button>
      </div>
      <div className="min-h-0 flex-1">{children(session)}</div>
    </div>
  );
}
