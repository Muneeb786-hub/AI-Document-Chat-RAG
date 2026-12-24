'use client';
import { ReactNode, useCallback, useEffect, useState } from 'react';
import { fetchWorkspaceSession, onSessionEnded, setActiveWorkspace, WorkspaceSession } from '@/lib/api';
import { Account, chooseWorkspace, fetchAccount, rememberWorkspace, signOut, WorkspaceSummary } from '@/lib/accounts';
import { ModeBar } from '@/components/layout/ModeBar';
import { Pick } from '@/components/common/Pick';
import type { Access } from '@/lib/access';
import { Card, ErrorText, useAction } from './forms';
import { SignInForm } from './SignInForm';

interface Open { account: Account; workspace: WorkspaceSummary | null; session: WorkspaceSession | null }

/** Read who is signed in and open one of their workspaces; membership may have changed since last time. */
async function openWorkspace(): Promise<Open | 'signed-out'> {
  const account = await fetchAccount();
  const workspace = account && chooseWorkspace(account.workspaces);
  setActiveWorkspace(workspace?.id ?? '');
  if (!account) return 'signed-out';
  return { account, workspace, session: workspace && await fetchWorkspaceSession() };
}

export function AccountGate({ children }: { children: (session: WorkspaceSession, access: Access) => ReactNode }) {
  const [open, setOpen] = useState<Open | 'signed-out' | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const { busy, error, run } = useAction();

  const load = async () => {
    const next = await openWorkspace();
    setNotice(null); setOpen(next);
  };
  const start = useCallback(() => {
    openWorkspace().then(setOpen, err => setFailed(err instanceof Error ? err.message : 'The server could not be reached.'));
  }, []);
  useEffect(() => { start(); }, [start]);
  useEffect(() => {
    onSessionEnded(() => {
      setActiveWorkspace(''); setNotice('Your session ended. Sign in again.'); setOpen('signed-out');
    });
    return () => onSessionEnded(null);
  }, []);

  if (failed) return <Card title="Document workspace"><ErrorText>{failed}</ErrorText><button onClick={() => { setFailed(null); start(); }} className="btn line">Try again</button></Card>;
  if (!open) return <Card title="Document workspace"><p role="status" className="small muted">Loading…</p></Card>;
  if (open === 'signed-out') return (
    <Card title="Sign in">
      {notice && <p role="status" className="small warn">{notice}</p>}
      <SignInForm onSignedIn={load} />
    </Card>
  );

  const { account, workspace, session } = open;
  const leave = () => run(async () => { await signOut(); setActiveWorkspace(''); setNotice(null); setOpen('signed-out'); });
  if (!workspace || !session) return (
    <Card title="No workspace yet">
      <p className="small muted">{account.email} does not belong to a workspace. Ask a workspace admin for an invitation link.</p>
      <ErrorText>{error}</ErrorText>
      <button disabled={busy} onClick={() => void leave()} className="btn line">Sign out</button>
    </Card>
  );
  const switchTo = (id: string) => { rememberWorkspace(id); void run(load); };
  const access: Access = { kind: 'accounts', account, workspace, busy, error, switchTo, reload: load, leave: () => void leave() };
  return (
    <div className="flex h-screen flex-col">
      <ModeBar mode={session.mode}>
        <Pick aria-label="Workspace" value={workspace.id} disabled={busy} onChange={event => switchTo(event.target.value)}>
          {account.workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </Pick>
        <span className="capitalize">{workspace.role}</span>
      </ModeBar>
      {error && <p role="alert" className="small bad px-4 py-2">{error}</p>}
      {/* A different workspace or role starts clean: no documents, answers or sources carry over. */}
      <div key={`${workspace.id}:${workspace.role}`} className="min-h-0 flex-1">{children(session, access)}</div>
    </div>
  );
}
