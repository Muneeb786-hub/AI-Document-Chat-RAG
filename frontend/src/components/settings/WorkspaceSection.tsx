'use client';
import { useState } from 'react';
import { ErrorText, Field, useAction } from '@/components/accounts/forms';
import type { Access } from '@/lib/access';
import { leaveWorkspace, renameWorkspace, ROLES } from '@/lib/accounts';
import type { Role } from '@/lib/api';

const roleName = (role: Role) => ROLES.find(item => item.value === role)!.label;

export function WorkspaceSection({ access: { account, workspace, busy, switchTo, reload } }: { access: Extract<Access, { kind: 'accounts' }> }) {
  const [name, setName] = useState(workspace.name);
  const [confirming, setConfirming] = useState(false);
  const renaming = useAction();
  const leaving = useAction();
  return <>
    <section aria-label="Your workspaces">
      <ul className="rows">
        {account.workspaces.map(item => (
          <li key={item.id}>
            <div><p className="t">{item.name}</p><p className="small muted">{roleName(item.role)}</p></div>
            {item.id === workspace.id ? <span className="small muted">Open now</span>
              : <button type="button" disabled={busy} aria-label={`Open ${item.name}`} onClick={() => switchTo(item.id)} className="btn line">Open</button>}
          </li>
        ))}
      </ul>
      <p className="small muted mt-2">To join another workspace, ask one of its admins to invite {account.email}, then open their link in this browser. Each workspace keeps its own documents and conversations.</p>
    </section>
    {workspace.role === 'admin' && <section aria-labelledby="rename-heading" className="part">
      <h3 id="rename-heading">Rename {workspace.name}</h3>
      <form className="form inline two" onSubmit={event => { event.preventDefault(); void renaming.run(async () => { await renameWorkspace(name); await reload(); }); }}>
        <Field label="Workspace name" required maxLength={80} value={name} onChange={event => setName(event.target.value)} />
        <button disabled={renaming.busy || name.trim() === workspace.name} className="btn line">Rename</button>
      </form>
      <ErrorText>{renaming.error}</ErrorText>
    </section>}
    <section aria-labelledby="leave-heading" className="part">
      <h3 id="leave-heading">Leave {workspace.name}</h3>
      <p className="small muted">You lose access at once, and your saved conversations here are erased. Documents you uploaded stay in the workspace.</p>
      <ErrorText>{leaving.error}</ErrorText>
      {confirming ? (
        <div className="actions mt-2">
          <button type="button" autoFocus onClick={() => setConfirming(false)} className="btn line">Stay</button>
          <button type="button" disabled={leaving.busy} onClick={() => void leaving.run(async () => { await leaveWorkspace(); await reload(); })} className="btn danger">Yes, leave</button>
        </div>
      ) : <button type="button" onClick={() => setConfirming(true)} className="btn line bad">Leave workspace</button>}
    </section>
  </>;
}
