'use client';
import { useState } from 'react';
import { signIn } from '@/lib/accounts';
import { buttonClass, ErrorText, Field, useAction } from './forms';

export function SignInForm({ email: fixedEmail, onSignedIn }: { email?: string; onSignedIn: () => Promise<void> }) {
  const [email, setEmail] = useState(fixedEmail ?? '');
  const [password, setPassword] = useState('');
  const { busy, error, run } = useAction();
  return (
    <form className="space-y-4" onSubmit={event => {
      event.preventDefault();
      void run(async () => { await signIn(email, password); setPassword(''); await onSignedIn(); });
    }}>
      <Field label="Email" type="email" autoComplete="username" required readOnly={fixedEmail !== undefined} value={email} onChange={event => setEmail(event.target.value)} />
      <Field label="Password" type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} />
      <ErrorText>{error}</ErrorText>
      <button disabled={busy} className={`${buttonClass} w-full`}>{busy ? 'Signing in…' : 'Sign in'}</button>
      <p className="text-xs text-slate-400">Forgot your password? Ask the person who runs this server for a reset link.</p>
    </form>
  );
}
