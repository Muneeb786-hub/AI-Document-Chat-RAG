'use client';
import { useEffect, useState } from 'react';
import { fetchUsage, resetDate, usageRows, WorkspaceUsage } from '@/lib/usage';
import { BillingSection } from './BillingSection';
import { ErrorText } from '@/components/accounts/forms';

const NOTES = { ok: '', near: 'Almost used up.', full: 'Limit reached.' };

/** Usage for every member, with the simulated plan controls below it for admins. */
export function UsageSection({ workspaceName, isAdmin }: { workspaceName: string; isAdmin: boolean }) {
  const [usage, setUsage] = useState<WorkspaceUsage | null>(null);
  const [changes, setChanges] = useState(0);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    fetchUsage().then(value => { if (active) setUsage(value); }, err => { if (active) setError(err instanceof Error ? err.message : 'Usage could not be loaded.'); });
    return () => { active = false; };
  }, [changes]);
  return (<>
    <section aria-label="Workspace usage">
      <ErrorText>{error}</ErrorText>
      {!usage && !error && <p role="status" className="small muted">Loading usage…</p>}
      {usage && <>
        {usage.simulated_plan && <p className="small">Plan: {usage.simulated_plan} <span className="muted">(simulated)</span></p>}
        <ul className="usage">
          {usageRows(usage).map(row => (
            <li key={row.label}>
              <div className="l"><span>{row.label}</span><span>{row.text}</span></div>
              <div role="meter" aria-label={row.label} aria-valuemin={0} aria-valuemax={Math.max(row.limit, 1)} aria-valuenow={Math.min(row.used, Math.max(row.limit, 1))} aria-valuetext={row.text} className="meter"><i style={{ width: `${Math.min(100, row.used / Math.max(row.limit, 1) * 100)}%` }} /></div>
              {row.state !== 'ok' && <p className="small warn mt-1">{NOTES[row.state]}</p>}
            </li>
          ))}
        </ul>
        <p className="small muted mt-4">
          Shared by everyone in {workspaceName}. Questions start again on {resetDate(usage.questions.resets_at)} (UTC). Deleting a document frees its space.
          {!usage.live && ' Demo answers are free and do not count.'}
        </p>
      </>}
    </section>
    {isAdmin && usage?.simulated_plan && <BillingSection onChanged={() => setChanges(count => count + 1)} />}
  </>);
}
