'use client';
import { FormEvent, ReactNode, useCallback, useEffect, useState } from 'react';
import { enableAccounts, fetchAccessMode, fetchWorkspaceSession, setWorkspaceToken, WorkspaceSession } from '@/lib/api';
import { AccountGate } from '@/components/accounts/AccountGate';
import type { Access } from '@/lib/access';
import { Card, ErrorText, Field } from '@/components/accounts/forms';
import { ModeBar } from './ModeBar';

/** The server decides between accounts and access tokens. */
export function WorkspaceGate({ children }: { children: (session: WorkspaceSession, access: Access) => ReactNode }) {
  const [mode, setMode] = useState<'token' | 'accounts' | 'unreachable' | null>(null);
  const check = useCallback(() => {
    fetchAccessMode().then(found => { if (found === 'accounts') enableAccounts(); setMode(found); }, () => setMode('unreachable'));
  }, []);
  useEffect(() => { check(); }, [check]);
  if (mode === 'accounts') return <AccountGate>{children}</AccountGate>;
  if (mode === 'token') return <TokenGate>{children}</TokenGate>;
  return (
    <Card title="Document workspace">
      {mode === null ? <p role="status" className="small muted">Connecting…</p> : <>
        <ErrorText>The server could not be reached.</ErrorText>
        <button onClick={() => { setMode(null); check(); }} className="btn line">Try again</button>
      </>}
    </Card>
  );
}

function TokenGate({ children }: { children: (session: WorkspaceSession, access: Access) => ReactNode }) {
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
    <Card title="Open your document workspace">
      <p className="small muted">Enter the access token from your administrator. A personal token opens your private documents. A shared workspace token opens documents that everyone with that token can see.</p>
      <form onSubmit={connect} className="stack">
        <Field label="Workspace access token" type="password" autoComplete="off" required value={token} onChange={event => setToken(event.target.value)}
          hint="The token stays in memory for this tab. Refreshing or disconnecting clears it." />
        <ErrorText>{error}</ErrorText>
        <button disabled={connecting || !token.trim()} className="btn primary">{connecting ? 'Connecting…' : 'Open workspace'}</button>
      </form>
    </Card>
  );
  const corpus = session.access === 'private_corpus' ? 'Private documents' : 'Shared documents';
  return (
    <div className="h-screen flex flex-col">
      <ModeBar mode={session.mode}><span>{corpus}</span></ModeBar>
      <div className="min-h-0 flex-1">{children(session, { kind: 'token', corpus, leave: disconnect })}</div>
    </div>
  );
}
