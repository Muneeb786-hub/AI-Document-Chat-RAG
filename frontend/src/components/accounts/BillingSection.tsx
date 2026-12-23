'use client';
import { useEffect, useState } from 'react';
import { Billing, BillingAction, billingStatus, eventText, fetchBilling, planLimits, simulateBilling } from '@/lib/billing';
import { ErrorText, quietButtonClass, useAction } from './forms';

const EVENT_BUTTONS: [BillingAction, string][] = [
  ['cancel', 'Cancel plan'], ['payment_failed', 'Simulate failed payment'],
  ['payment_succeeded', 'Simulate successful payment'], ['period_ended', 'End billing period'],
];

/** Demonstration controls for workspace admins. The server decides which actions are possible. */
export function BillingSection({ onChanged }: { onChanged: () => void }) {
  const [billing, setBilling] = useState<Billing | null>(null);
  const { busy, error, setError, run } = useAction();
  useEffect(() => {
    let active = true;
    fetchBilling().then(value => { if (active) setBilling(value); }, err => { if (active) setError(err instanceof Error ? err.message : 'Plans could not be loaded.'); });
    return () => { active = false; };
  }, [setError]);
  const act = (action: BillingAction, version: number) => run(async () => {
    try { setBilling(await simulateBilling(action, version)); onChanged(); }
    catch (err) { setBilling(await fetchBilling()); onChanged(); throw err; }
  });
  return (
    <section aria-label="Simulated billing" className="space-y-3 border-t border-slate-800 pt-4">
      <h3 className="text-sm font-semibold">Plans <span className="ml-1 rounded bg-amber-950 px-2 py-0.5 text-xs font-normal text-amber-200">Simulated</span></h3>
      <p className="text-sm text-slate-400">A demonstration only. Prices, subscriptions and payments are not real, no card is needed, and nothing is charged.</p>
      <ErrorText>{error}</ErrorText>
      {!billing && !error && <p role="status" className="text-sm text-slate-400">Loading plans…</p>}
      {billing && <>
        <p role="status" className="text-sm">{billingStatus(billing)}</p>
        <ul className="space-y-2">
          {billing.plans.map(plan => {
            const { id } = plan;
            return (
              <li key={plan.name} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 p-3 text-sm">
                <div className="min-w-0 flex-1 basis-48">
                  <p className="font-medium">{plan.name} <span className="font-normal text-slate-400">${plan.demo_price_usd}/month demo price</span></p>
                  <p className="text-xs text-slate-400">{planLimits(plan)}</p>
                </div>
                {id === billing.plan && <span className="text-xs text-emerald-300">Current</span>}
                {id && billing.actions.includes(id) && (
                  <button disabled={busy} onClick={() => void act(id, billing.version)} className={quietButtonClass}>{id === billing.plan ? 'Keep' : 'Switch to'} {plan.name}</button>
                )}
              </li>
            );
          })}
        </ul>
        <div className="flex flex-wrap gap-2">
          {EVENT_BUTTONS.filter(([action]) => billing.actions.includes(action)).map(([action, label]) => (
            <button key={action} disabled={busy} onClick={() => void act(action, billing.version)} className={quietButtonClass}>{label}</button>
          ))}
        </div>
        <p className="text-xs text-slate-400">Moving to lower limits never deletes anything. You can still read, export and delete, but not add more until you are under the limit.</p>
        {billing.events.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer">Recent simulated events</summary>
            <ol className="mt-2 space-y-1 text-xs text-slate-300">
              {billing.events.map(event => <li key={event.sequence}>{new Date(event.created_at * 1000).toLocaleString()} · {eventText(event, billing.plans)}</li>)}
            </ol>
          </details>
        )}
      </>}
    </section>
  );
}
