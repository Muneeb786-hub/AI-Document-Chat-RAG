'use client';
import { FormEvent, ReactNode, useCallback, useEffect, useState } from 'react';
import { enableAccounts, fetchAccessMode, fetchWorkspaceSession, setWorkspaceToken, WorkspaceSession } from '@/lib/api';
import { AccountGate } from '@/components/accounts/AccountGate';
import { Card, ErrorText, quietButtonClass } from '@/components/accounts/forms';
import { ModeBar } from './ModeBar';

/** The server decides between accounts and access tokens. */
export function WorkspaceGate({ children }: { children: (session: WorkspaceSession) => ReactNode }) {
  const [mode, setMode] = useState<'token' | 'accounts' | 'unreachable' | null>(null);
  const check = useCallback(() => {
    fetchAccessMode().then(found => { if (found === 'accounts') enableAccounts(); setMode(found); }, () => setMode('unreachable'));
  }, []);
  useEffect(() => { check(); }, [check]);
  if (mode === 'accounts') return <AccountGate>{children}</AccountGate>;
  if (mode === 'token') return <TokenGate>{children}</TokenGate>;
  return (
    <Card title="Document workspace">
      {mode === null ? <p role="status" className="text-sm text-slate-400">Connecting…</p> : <>
        <ErrorText>The server could not be reached.</ErrorText>
        <button onClick={() => { setMode(null); check(); }} className={quietButtonClass}>Try again</button>
      </>}
    </Card>
  );
}

function TokenGate({ children }: { children: (session: WorkspaceSession) => ReactNode }) {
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
      <ModeBar mode={session.mode}>
        <span>{session.access === 'private_corpus' ? 'Private corpus' : 'Legacy shared corpus'}</span>
        <button onClick={disconnect} className="underline shrink-0">Disconnect</button>
      </ModeBar>
      <div className="min-h-0 flex-1">{children(session)}</div>
    </div>
  );
}
