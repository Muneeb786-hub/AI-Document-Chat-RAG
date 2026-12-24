'use client';
import { useState } from 'react';
import { Field, NewPasswordForm } from '@/components/accounts/forms';
import { Account, changePassword } from '@/lib/accounts';

export function ProfileSection({ account }: { account: Account }) {
  const [current, setCurrent] = useState('');
  const [saved, setSaved] = useState(0);
  return <>
    <p className="name">{account.display_name}</p>
    <p className="name small muted">{account.email}</p>
    <section aria-labelledby="password-heading" className="part">
      <h3 id="password-heading">Change password</h3>
      <p className="small muted">This signs you out in every other browser.</p>
      <NewPasswordForm key={saved} submitLabel="Change password" email={account.email} onSubmit={async password => {
        await changePassword(current, password); setCurrent(''); setSaved(count => count + 1);
      }}>
        <Field label="Current password" type="password" autoComplete="current-password" required value={current} onChange={event => setCurrent(event.target.value)} />
      </NewPasswordForm>
      <p role="status" className="small">{saved > 0 && 'Password changed.'}</p>
    </section>
  </>;
}
