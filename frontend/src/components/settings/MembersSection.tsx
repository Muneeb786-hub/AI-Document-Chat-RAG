'use client';
import { useCallback, useEffect, useState } from 'react';
import { Pick } from '@/components/common/Pick';
import { ErrorText, Field, useAction } from '@/components/accounts/forms';
import type { Role } from '@/lib/api';
import {
  Account, cancelInvitation, changeRole, fetchInvitations, fetchMembers, Invitation, inviteMember, Member, removeMember, ROLES,
} from '@/lib/accounts';

const fetchPeople = () => Promise.all([fetchMembers(), fetchInvitations()]);
const RoleOptions = () => ROLES.map(role => <option key={role.value} value={role.value}>{role.label}</option>);

export function MembersSection({ account, onChanged }: { account: Account; onChanged: () => Promise<void> }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [removing, setRemoving] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('reader');
  const [link, setLink] = useState<{ email: string; url: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const { busy, error, setError, run } = useAction();

  const show = useCallback(([people, open]: [Member[], Invitation[]]) => { setMembers(people); setInvitations(open); }, []);
  const load = async () => show(await fetchPeople());
  useEffect(() => {
    fetchPeople().then(show).catch(err => setError(err instanceof Error ? err.message : 'Members could not be loaded.'));
  }, [show, setError]);

  // Changing your own role can end your access to this section, so the workspace is reloaded instead.
  const update = (member: Member, action: () => Promise<void>) => run(async () => {
    await action(); setRemoving(null);
    await (member.id === account.id ? onChanged() : load());
  });

  return <>
    <ErrorText>{error}</ErrorText>
    {!members && !error && <p role="status" className="small muted">Loading members…</p>}
    <ul className="rows wrap">
      {members?.map(member => (
        <li key={member.id}>
          <div>
            <p className="t">{member.display_name}{member.id === account.id && ' (you)'}</p>
            <p className="small muted">{member.email}{member.status === 'invited' && ', not activated yet'}{member.status === 'disabled' && ', disabled'}</p>
            {removing === member.id && <p className="small warn">This also erases their saved conversations here.</p>}
          </div>
          {removing === member.id ? <>
            <button type="button" autoFocus onClick={() => setRemoving(null)} className="btn line">Keep</button>
            <button type="button" disabled={busy} onClick={() => void update(member, () => removeMember(member.id))} className="btn danger">Yes, remove</button>
          </> : <>
            <Pick aria-label={`Role of ${member.email}`} value={member.role} disabled={busy}
              onChange={event => { const next = event.target.value as Role; void update(member, () => changeRole(member.id, next)); }}><RoleOptions /></Pick>
            {member.id !== account.id ? <button type="button" aria-label={`Remove ${member.email}`} onClick={() => setRemoving(member.id)} className="btn">Remove</button>
              : <span aria-hidden className="btn invisible max-[719px]:hidden">Remove</span>}
          </>}
        </li>
      ))}
    </ul>

    <section aria-labelledby="invite-heading" className="part">
      <h3 id="invite-heading">Invite someone</h3>
      <p className="small muted">Creates a link that works once and expires in 72 hours. No email is sent. Someone who already has an account keeps their other workspaces.</p>
      <form className="form inline" onSubmit={event => {
        event.preventDefault();
        void run(async () => {
          const created = await inviteMember(email, role);
          setCopied(false); setEmail('');
          setLink({ email: created.email, url: `${window.location.origin}/invite#token=${created.token}` });
          await load();
        });
      }}>
        <Field label="Email" type="email" required value={email} onChange={event => setEmail(event.target.value)} />
        <div className="field"><label htmlFor="invite-role">Role</label>
          <Pick box id="invite-role" value={role} aria-describedby="role-hint" onChange={event => setRole(event.target.value as Role)}><RoleOptions /></Pick></div>
        <button disabled={busy} className="btn primary">Create link</button>
      </form>
      <p id="role-hint" className="tiny muted">{ROLES.find(item => item.value === role)!.label}: {ROLES.find(item => item.value === role)!.description.toLowerCase()}.</p>
      {link && (
        <div role="status" className="notice wide mt-2">
          <p>Send this link privately to {link.email}. It works once, expires in 72 hours, and is not shown again.</p>
          <div className="flex gap-2">
            <input aria-label="Invitation link" readOnly value={link.url} onFocus={event => event.target.select()} className="input" />
            <button type="button" onClick={() => navigator.clipboard.writeText(link.url).then(() => setCopied(true), () => setError('Copying is blocked. Select the link and copy it.'))} className="btn line">{copied ? 'Copied' : 'Copy'}</button>
          </div>
        </div>
      )}
      {invitations.length > 0 && <ul aria-label="Open invitations" className="rows wrap">
        {invitations.map(item => (
          <li key={item.id}>
            <div><p className="t">{item.email}</p><p className="small muted">{ROLES.find(({ value }) => value === item.role)!.label}, open until {new Date(item.expires_at * 1000).toLocaleString()}</p></div>
            <button type="button" aria-label={`Cancel invitation for ${item.email}`} disabled={busy} className="btn"
              onClick={() => void run(async () => { await cancelInvitation(item.id); if (link?.email === item.email) setLink(null); await load(); })}>Cancel</button>
          </li>
        ))}
      </ul>}
    </section>
  </>;
}
