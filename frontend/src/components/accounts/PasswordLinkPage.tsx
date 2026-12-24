'use client';
import Link from 'next/link';
import { useState } from 'react';
import { enableAccounts } from '@/lib/api';
import { setPasswordFromLink } from '@/lib/accounts';
import { useLinkToken } from '@/lib/linkToken';
import { Card, NewPasswordForm } from './forms';

export const MISSING_LINK = 'This page needs a one-time link. Open the link you were sent again, or ask for a new one.';

export function PasswordLinkPage({ action, title, intro }: { action: 'activate' | 'reset-password'; title: string; intro: string }) {
  const token = useLinkToken();
  const [done, setDone] = useState(false);
  if (done) return (
    <Card title="Password saved">
      <p role="status" className="small">You can now sign in with your new password.</p>
      <Link href="/" className="btn primary">Go to sign in</Link>
    </Card>
  );
  return (
    <Card title={title}>
      <p className="small muted">{token === '' ? MISSING_LINK : intro}</p>
      {token && <NewPasswordForm submitLabel="Save password" onSubmit={async password => {
        enableAccounts();
        await setPasswordFromLink(action, token, password);
        setDone(true);
      }} />}
    </Card>
  );
}
