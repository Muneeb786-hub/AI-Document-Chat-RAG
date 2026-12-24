'use client';
import { useEffect, useState } from 'react';
import { fetchUsage, resetDate, usageRows, WorkspaceUsage } from '@/lib/usage';
import { BillingSection } from './BillingSection';
import { ErrorText } from './forms';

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
    <section aria-label="Workspace usage" className="space-y-3 border-t border-slate-800 pt-4">
      <h3 className="text-sm font-semibold">Usage in {workspaceName}</h3>
      <ErrorText>{error}</ErrorText>
      {!usage && !error && <p role="status" className="text-sm text-slate-400">Loading usage…</p>}
      {usage && <>
        {usage.simulated_plan && <p className="text-sm">Plan: {usage.simulated_plan} <span className="text-slate-400">(simulated)</span></p>}
        <ul className="space-y-3">
          {usageRows(usage).map(row => (
            <li key={row.label} className="space-y-1 text-sm">
              <div className="flex flex-wrap justify-between gap-x-4"><span>{row.label}</span><span className="text-slate-300">{row.text}</span></div>
              <meter aria-label={row.label} min={0} max={Math.max(row.limit, 1)} high={row.limit * 0.8} value={row.used} aria-valuetext={row.text} className="block w-full" />
              {row.state !== 'ok' && <p className="text-xs text-amber-200">{NOTES[row.state]}</p>}
            </li>
          ))}
        </ul>
        <p className="text-xs text-slate-400">
          These are totals for everyone in the workspace. Questions start again on {resetDate(usage.questions.resets_at)} (UTC). Deleting a document frees its space.
          {!usage.live && ' Demo answers are free and do not count.'}
        </p>
      </>}
    </section>
    {isAdmin && usage?.simulated_plan && <BillingSection onChanged={() => setChanges(count => count + 1)} />}
  </>);
}
