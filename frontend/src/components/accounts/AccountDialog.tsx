'use client';
import { useState } from 'react';
import { ModalFrame } from '@/components/common/ModalFrame';
import { Account, changePassword, leaveWorkspace, WorkspaceSummary } from '@/lib/accounts';
import { UsageSection } from './UsageSection';
import { ErrorText, Field, NewPasswordForm, quietButtonClass, useAction } from './forms';

export function AccountDialog({ account, workspace, onLeft, onClose }: {
  account: Account; workspace: WorkspaceSummary; onLeft: () => Promise<void>; onClose: () => void;
}) {
  const [current, setCurrent] = useState('');
  const [saved, setSaved] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const leaving = useAction();
  return (
    <ModalFrame label="Your account" onClose={onClose} className="w-[28rem] p-6">
      <div className="space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold">Your account</h2>
            <p className="break-words text-sm text-slate-400">{account.display_name}, {account.email}</p>
          </div>
          <button onClick={onClose} className={quietButtonClass}>Close</button>
        </div>
        <section aria-labelledby="account-workspaces" className="space-y-3">
          <h3 id="account-workspaces" className="text-sm font-semibold">Your workspaces</h3>
          <ul className="space-y-1 text-sm">
            {account.workspaces.map(item => <li key={item.id} className="break-words">{item.name}, {item.role}{item.id === workspace.id && ' (open now)'}</li>)}
          </ul>
          <p className="text-sm text-slate-400">To join another workspace, ask one of its admins to invite {account.email}. Open their link in this browser, then switch with the workspace menu at the top of the page. Each workspace keeps its own documents and conversations.</p>
          {workspace.role === 'admin' && <p className="text-sm text-slate-400">To add someone to {workspace.name}, close this window and choose Members.</p>}
        </section>
        <section className="space-y-3 border-t border-slate-800 pt-4">
          <h3 className="text-sm font-semibold">Change password</h3>
          <p className="text-sm text-slate-400">This signs you out in every other browser.</p>
          <NewPasswordForm key={saved} submitLabel="Change password" email={account.email} onSubmit={async password => {
            await changePassword(current, password); setCurrent(''); setSaved(count => count + 1);
          }}>
            <Field label="Current password" type="password" autoComplete="current-password" required value={current} onChange={event => setCurrent(event.target.value)} />
          </NewPasswordForm>
          <p role="status" className="text-sm text-emerald-300">{saved > 0 && 'Password changed.'}</p>
        </section>
        <UsageSection workspaceName={workspace.name} isAdmin={workspace.role === 'admin'} />
        <section className="space-y-3 border-t border-slate-800 pt-4">
          <h3 className="text-sm font-semibold">Leave {workspace.name}</h3>
          <p className="text-sm text-slate-400">You lose access at once, and your saved conversations here are erased. Documents you uploaded stay in the workspace.</p>
          <ErrorText>{leaving.error}</ErrorText>
          {confirming ? (
            <div className="flex flex-wrap gap-2">
              <button disabled={leaving.busy} onClick={() => void leaving.run(async () => { await leaveWorkspace(); await onLeft(); })} className="rounded-lg bg-red-700 px-3 py-2 text-sm hover:bg-red-600 disabled:opacity-50">Yes, leave</button>
              <button onClick={() => setConfirming(false)} className={quietButtonClass}>Stay</button>
            </div>
          ) : <button onClick={() => setConfirming(true)} className={quietButtonClass}>Leave workspace</button>}
        </section>
      </div>
    </ModalFrame>
  );
}
