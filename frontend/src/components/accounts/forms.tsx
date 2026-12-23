'use client';
import { FormEvent, ReactNode, useId, useState } from 'react';
import { PASSWORD_MAX, passwordProblem } from '@/lib/accounts';

export const buttonClass = 'rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50';
export const quietButtonClass = 'rounded-lg border border-slate-700 px-3 py-2 text-sm hover:bg-slate-800 disabled:opacity-50';
export const inputClass = 'w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm';

export function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md space-y-4 rounded-2xl border border-slate-800 bg-slate-900 p-6">
        <h1 className="text-xl font-semibold">{title}</h1>
        {children}
      </div>
    </main>
  );
}

export function Field({ label, hint, ...input }: { label: string; hint?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm">{label}</label>
      <input id={id} aria-describedby={hint ? `${id}-hint` : undefined} className={inputClass} {...input} />
      {hint && <p id={`${id}-hint`} className="text-xs text-slate-400">{hint}</p>}
    </div>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  return children ? <p role="alert" className="text-sm text-red-300">{children}</p> : null;
}

/** Runs one form action at a time and keeps its error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(null);
    try { await action(); }
    catch (err) { setError(err instanceof Error ? err.message : 'The request failed. Please retry.'); }
    finally { setBusy(false); }
  }
  return { busy, error, setError, run };
}

/** New password entered twice, with optional fields above it. */
export function NewPasswordForm({ submitLabel, email, children, onSubmit }: {
  submitLabel: string; email?: string; children?: ReactNode; onSubmit: (password: string) => Promise<void>;
}) {
  const [password, setPassword] = useState('');
  const [repeated, setRepeated] = useState('');
  const { busy, error, setError, run } = useAction();
  function submit(event: FormEvent) {
    event.preventDefault();
    const problem = passwordProblem(password, repeated);
    if (problem) return setError(problem);
    void run(() => onSubmit(password));
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      {/* Lets password managers save the new password under the right email. */}
      {email && <input type="email" autoComplete="username" value={email} readOnly hidden />}
      {children}
      <Field label="New password" type="password" autoComplete="new-password" required maxLength={PASSWORD_MAX * 2} value={password}
        onChange={event => setPassword(event.target.value)} hint="15 to 128 characters. Several unrelated words work well." />
      <Field label="Repeat new password" type="password" autoComplete="new-password" required value={repeated} onChange={event => setRepeated(event.target.value)} />
      <ErrorText>{error}</ErrorText>
      <button disabled={busy} className={`${buttonClass} w-full`}>{busy ? 'Saving…' : submitLabel}</button>
    </form>
  );
}
