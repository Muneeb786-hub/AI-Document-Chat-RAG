'use client';
import { ChevronRight } from 'lucide-react';
import { FormEvent, ReactNode, useId, useState } from 'react';
import { PASSWORD_MAX, passwordProblem } from '@/lib/accounts';
import { splitReferences } from '@/lib/errors';

export function Card({ title, children }: { title: string; children: ReactNode }) {
  return <main className="gate"><div><h1>{title}</h1>{children}</div></main>;
}

export function Field({ label, hint, ...input }: { label: string; hint?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-describedby={hint ? `${id}-hint` : undefined} className="input" {...input} />
      {hint && <p id={`${id}-hint`} className="tiny muted">{hint}</p>}
    </div>
  );
}

/** Request IDs, kept out of the message and opened only when someone needs them. */
export function TechnicalDetails({ references }: { references: string[] }) {
  return references.length > 0 && (
    <details className="tech">
      <summary><ChevronRight aria-hidden className="icon" />Technical details</summary>
      {references.map(reference => <p key={reference} className="tiny muted name">Reference: {reference}</p>)}
    </details>
  );
}

export function ErrorText({ children }: { children: string | null | undefined }) {
  if (!children) return null;
  const { message, references } = splitReferences(children);
  return <><p role="alert" className="small bad name">{message}</p><TechnicalDetails references={references} /></>;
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
    <form onSubmit={submit} className="form">
      {/* Lets password managers save the new password under the right email. */}
      {email && <input type="email" autoComplete="username" value={email} readOnly hidden />}
      {children}
      <Field label="New password" type="password" autoComplete="new-password" required maxLength={PASSWORD_MAX * 2} value={password}
        onChange={event => setPassword(event.target.value)} hint="15 to 128 characters. Several unrelated words work well." />
      <Field label="Repeat new password" type="password" autoComplete="new-password" required value={repeated} onChange={event => setRepeated(event.target.value)} />
      <ErrorText>{error}</ErrorText>
      <button disabled={busy} className="btn primary">{busy ? 'Saving…' : submitLabel}</button>
    </form>
  );
}
