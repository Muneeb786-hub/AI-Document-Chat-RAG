'use client';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { buttonClass, Card, ErrorText, Field, NewPasswordForm, quietButtonClass, useAction } from '@/components/accounts/forms';
import { MISSING_LINK } from '@/components/accounts/PasswordLinkPage';
import { SignInForm } from '@/components/accounts/SignInForm';
import { enableAccounts } from '@/lib/api';
import {
  acceptInvitation, Account, fetchAccount, fetchInvitation, InvitationDetails, joinWorkspace, rememberWorkspace, ROLES, signIn, signOut,
} from '@/lib/accounts';
import { useLinkToken } from '@/lib/linkToken';

async function openInvitation(token: string): Promise<[InvitationDetails, Account | null]> {
  enableAccounts();
  const details = await fetchInvitation(token);
  return [details, details.has_account ? await fetchAccount() : null];
}

export default function InvitePage() {
  const token = useLinkToken();
  const router = useRouter();
  const [invitation, setInvitation] = useState<InvitationDetails | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState('');
  const joining = useAction();

  useEffect(() => {
    if (!token) return;
    openInvitation(token).then(([details, person]) => { setAccount(person); setInvitation(details); },
      err => setError(err instanceof Error ? err.message : 'The invitation could not be opened.'));
  }, [token]);

  async function join() {
    rememberWorkspace((await joinWorkspace(token!)).id);
    router.replace('/');
  }

  if (!token || error) return (
    <Card title="Join a workspace">
      {token === '' && <p className="text-sm text-slate-400">{MISSING_LINK}</p>}
      <ErrorText>{error}</ErrorText>
    </Card>
  );
  if (!invitation) return <Card title="Join a workspace"><p role="status" className="text-sm text-slate-400">Opening your invitation…</p></Card>;

  const role = ROLES.find(item => item.value === invitation.role)!;
  return (
    <Card title={`Join ${invitation.workspace}`}>
      <p className="text-sm text-slate-300">{invitation.email} is invited as {role.label.toLowerCase()}. {role.description}.</p>
      {!invitation.has_account ? (
        <NewPasswordForm submitLabel="Create account and join" email={invitation.email} onSubmit={async password => {
          await acceptInvitation(token, name, password);
          await signIn(invitation.email, password);
          router.replace('/');
        }}>
          <Field label="Your name" autoComplete="name" required maxLength={80} value={name} onChange={event => setName(event.target.value)} />
        </NewPasswordForm>
      ) : account?.email === invitation.email ? (
        <>
          <ErrorText>{joining.error}</ErrorText>
          <button disabled={joining.busy} onClick={() => void joining.run(join)} className={`${buttonClass} w-full`}>Join workspace</button>
        </>
      ) : account ? (
        <>
          <p className="text-sm text-slate-400">You are signed in as {account.email}. Sign out to use this invitation.</p>
          <ErrorText>{joining.error}</ErrorText>
          <button disabled={joining.busy} onClick={() => void joining.run(async () => { await signOut(); setAccount(null); })} className={quietButtonClass}>Sign out</button>
        </>
      ) : (
        <>
          <p className="text-sm text-slate-400">You already have an account. Sign in to join.</p>
          <SignInForm email={invitation.email} onSignedIn={join} />
        </>
      )}
    </Card>
  );
}
