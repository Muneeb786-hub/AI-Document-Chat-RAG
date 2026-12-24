'use client';
import { useCallback, useEffect, useState } from 'react';
import { ModalFrame } from '@/components/common/ModalFrame';
import type { Role } from '@/lib/api';
import {
  Account, cancelInvitation, changeRole, fetchInvitations, fetchMembers, Invitation, inviteMember, Member, removeMember, renameWorkspace, ROLES, WorkspaceSummary,
} from '@/lib/accounts';
import { buttonClass, ErrorText, Field, quietButtonClass, useAction } from './forms';

const selectClass = 'rounded-lg border border-slate-700 bg-slate-950 p-2 text-sm disabled:opacity-50';
const fetchPeople = () => Promise.all([fetchMembers(), fetchInvitations()]);
const RoleOptions = () => ROLES.map(role => <option key={role.value} value={role.value}>{role.label}</option>);

export function MembersDialog({ account, workspace, onChanged, onClose }: {
  account: Account; workspace: WorkspaceSummary; onChanged: () => Promise<void>; onClose: () => void;
}) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [removing, setRemoving] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('reader');
  const [link, setLink] = useState<{ email: string; url: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [name, setName] = useState(workspace.name);
  const { busy, error, setError, run } = useAction();

  const show = useCallback(([people, open]: [Member[], Invitation[]]) => { setMembers(people); setInvitations(open); }, []);
  const load = async () => show(await fetchPeople());
  useEffect(() => {
    fetchPeople().then(show).catch(err => setError(err instanceof Error ? err.message : 'Members could not be loaded.'));
  }, [show, setError]);

  // Changing your own role can end your access to this dialog, so the workspace is reloaded instead.
  const update = (member: Member, action: () => Promise<void>) => run(async () => {
    await action(); setRemoving(null);
    await (member.id === account.id ? onChanged() : load());
  });

  return (
    <ModalFrame label="Workspace members" onClose={onClose} className="w-[44rem] p-6">
      <div className="space-y-6">
        <div className="flex items-start justify-between gap-4">
          <h2 className="min-w-0 break-words text-lg font-semibold">Members of {workspace.name}</h2>
          <button onClick={onClose} className={quietButtonClass}>Close</button>
        </div>
        <ErrorText>{error}</ErrorText>

        <section className="space-y-2">
          {!members && !error && <p role="status" className="text-sm text-slate-400">Loading members…</p>}
          <ul className="divide-y divide-slate-800">
            {members?.map(member => (
              <li key={member.id} className="flex flex-wrap items-center gap-3 py-3">
                <div className="min-w-0 flex-1 basis-48">
                  <p className="break-words text-sm">{member.display_name}{member.id === account.id && ' (you)'}</p>
                  <p className="break-words text-xs text-slate-400">{member.email}{member.status === 'invited' && ', not activated yet'}{member.status === 'disabled' && ', disabled'}</p>
                </div>
                <select aria-label={`Role of ${member.email}`} value={member.role} disabled={busy} className={selectClass}
                  onChange={event => { const next = event.target.value as Role; void update(member, () => changeRole(member.id, next)); }}><RoleOptions /></select>
                {member.id !== account.id && (removing === member.id ? (
                  <span className="flex flex-wrap gap-2">
                    <button disabled={busy} onClick={() => void update(member, () => removeMember(member.id))} className="rounded-lg bg-red-700 px-3 py-2 text-sm hover:bg-red-600 disabled:opacity-50">Yes, remove</button>
                    <button onClick={() => setRemoving(null)} className={quietButtonClass}>Keep</button>
                    <span className="self-center text-xs text-amber-200">Also erases their saved conversations here.</span>
                  </span>
                ) : <button aria-label={`Remove ${member.email}`} onClick={() => setRemoving(member.id)} className={quietButtonClass}>Remove</button>)}
              </li>
            ))}
          </ul>
        </section>

        <section className="space-y-3 border-t border-slate-800 pt-4">
          <h3 className="text-sm font-semibold">Invite someone</h3>
          <form className="flex flex-wrap items-end gap-3" onSubmit={event => {
            event.preventDefault();
            void run(async () => {
              const created = await inviteMember(email, role);
              setCopied(false); setEmail('');
              setLink({ email: created.email, url: `${window.location.origin}/invite#token=${created.token}` });
              await load();
            });
          }}>
            <div className="min-w-0 flex-1 basis-56"><Field label="Email" type="email" required value={email} onChange={event => setEmail(event.target.value)} /></div>
            <div className="space-y-1.5"><label htmlFor="invite-role" className="block text-sm">Role</label>
              <select id="invite-role" value={role} onChange={event => setRole(event.target.value as Role)} className={`${selectClass} block p-3`}><RoleOptions /></select></div>
            <button disabled={busy} className={buttonClass}>Create link</button>
          </form>
          <p className="text-xs text-slate-400">{ROLES.find(item => item.value === role)!.description}. No email is sent. Someone who already has an account keeps their other workspaces and can switch between them.</p>
          {link && (
            <div role="status" className="space-y-2 rounded-lg border border-emerald-800 bg-emerald-950/40 p-3 text-sm">
              <p>Send this link privately to {link.email}. It works once, expires in 72 hours, and is not shown again.</p>
              <div className="flex gap-2">
                <input aria-label="Invitation link" readOnly value={link.url} onFocus={event => event.target.select()} className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 p-2 font-mono text-xs" />
                <button onClick={() => navigator.clipboard.writeText(link.url).then(() => setCopied(true), () => setError('Copying is blocked. Select the link and copy it.'))} className={quietButtonClass}>{copied ? 'Copied' : 'Copy'}</button>
              </div>
            </div>
          )}
          {invitations.length > 0 && <ul aria-label="Open invitations" className="divide-y divide-slate-800">
            {invitations.map(item => (
              <li key={item.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                <span className="min-w-0 flex-1 break-words">{item.email}, {item.role}, open until {new Date(item.expires_at * 1000).toLocaleString()}</span>
                <button aria-label={`Cancel invitation for ${item.email}`} disabled={busy} className={quietButtonClass}
                  onClick={() => void run(async () => { await cancelInvitation(item.id); if (link?.email === item.email) setLink(null); await load(); })}>Cancel</button>
              </li>
            ))}
          </ul>}
        </section>

        <form className="flex flex-wrap items-end gap-3 border-t border-slate-800 pt-4" onSubmit={event => {
          event.preventDefault();
          void run(async () => { await renameWorkspace(name); await onChanged(); });
        }}>
          <div className="min-w-0 flex-1 basis-56"><Field label="Workspace name" required maxLength={80} value={name} onChange={event => setName(event.target.value)} /></div>
          <button disabled={busy || name.trim() === workspace.name} className={quietButtonClass}>Rename</button>
        </form>
      </div>
    </ModalFrame>
  );
}
