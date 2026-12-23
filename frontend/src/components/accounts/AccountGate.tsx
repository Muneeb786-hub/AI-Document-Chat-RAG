'use client';
import { ReactNode, useCallback, useEffect, useState } from 'react';
import { fetchWorkspaceSession, onSessionEnded, setActiveWorkspace, WorkspaceSession } from '@/lib/api';
import { Account, chooseWorkspace, fetchAccount, rememberWorkspace, signOut, WorkspaceSummary } from '@/lib/accounts';
import { ModeBar } from '@/components/layout/ModeBar';
import { AccountDialog } from './AccountDialog';
import { Card, ErrorText, quietButtonClass, useAction } from './forms';
import { MembersDialog } from './MembersDialog';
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

export function AccountGate({ children }: { children: (session: WorkspaceSession) => ReactNode }) {
  const [open, setOpen] = useState<Open | 'signed-out' | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [dialog, setDialog] = useState<'members' | 'account' | null>(null);
  const { busy, error, run } = useAction();

  const load = async () => {
    const next = await openWorkspace();
    setNotice(null); setDialog(null); setOpen(next);
  };
  const start = useCallback(() => {
    openWorkspace().then(setOpen, err => setFailed(err instanceof Error ? err.message : 'The server could not be reached.'));
  }, []);
  useEffect(() => { start(); }, [start]);
  useEffect(() => {
    onSessionEnded(() => {
      setActiveWorkspace(''); setDialog(null); setNotice('Your session ended. Sign in again.'); setOpen('signed-out');
    });
    return () => onSessionEnded(null);
  }, []);

  if (failed) return <Card title="Document workspace"><ErrorText>{failed}</ErrorText><button onClick={() => { setFailed(null); start(); }} className={quietButtonClass}>Try again</button></Card>;
  if (!open) return <Card title="Document workspace"><p role="status" className="text-sm text-slate-400">Loading…</p></Card>;
  if (open === 'signed-out') return (
    <Card title="Sign in">
      {notice && <p role="status" className="text-sm text-amber-200">{notice}</p>}
      <SignInForm onSignedIn={load} />
    </Card>
  );

  const { account, workspace, session } = open;
  const leave = () => run(async () => { await signOut(); setActiveWorkspace(''); setNotice(null); setOpen('signed-out'); });
  if (!workspace || !session) return (
    <Card title="No workspace yet">
      <p className="text-sm text-slate-400">{account.email} does not belong to a workspace. Ask a workspace admin for an invitation link.</p>
      <ErrorText>{error}</ErrorText>
      <button disabled={busy} onClick={() => void leave()} className={quietButtonClass}>Sign out</button>
    </Card>
  );
  return (
    <div className="flex h-screen flex-col">
      <ModeBar mode={session.mode}>
        <label className="flex min-w-0 items-center gap-2">
          <span className="sr-only">Workspace</span>
          <select value={workspace.id} disabled={busy} className="min-w-0 max-w-48 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            onChange={event => { rememberWorkspace(event.target.value); void run(load); }}>
            {account.workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <span className="capitalize">{workspace.role}</span>
        {workspace.role === 'admin' && <button onClick={() => setDialog('members')} className="underline">Members</button>}
        <button onClick={() => setDialog('account')} className="underline">Account</button>
        <button disabled={busy} onClick={() => void leave()} className="underline">Sign out</button>
      </ModeBar>
      {error && <p role="alert" className="bg-red-950 px-4 py-2 text-sm text-red-200">{error}</p>}
      {/* A different workspace or role starts clean: no documents, answers or sources carry over. */}
      <div key={`${workspace.id}:${workspace.role}`} className="min-h-0 flex-1">{children(session)}</div>
      {dialog === 'members' && <MembersDialog account={account} workspace={workspace} onChanged={load} onClose={() => setDialog(null)} />}
      {dialog === 'account' && <AccountDialog account={account} workspace={workspace} onLeft={load} onClose={() => setDialog(null)} />}
    </div>
  );
}
