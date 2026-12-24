'use client';
import { ChevronRight } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Billing, BillingAction, billingStatus, eventText, fetchBilling, planLimits, simulateBilling } from '@/lib/billing';
import { ErrorText, useAction } from '@/components/accounts/forms';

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
    <section aria-label="Simulated billing" className="part">
      <h3>Simulated plans</h3>
      <p className="small muted">A demonstration only. Prices, subscriptions and payments are not real, no card is needed, and nothing is charged.</p>
      <ErrorText>{error}</ErrorText>
      {!billing && !error && <p role="status" className="small muted">Loading plans…</p>}
      {billing && <>
        <p role="status" className="small">{billingStatus(billing)}</p>
        <ul className="rows wrap">
          {billing.plans.map(plan => {
            const { id } = plan;
            return (
              <li key={plan.name}>
                <div>
                  <p className="t">{plan.name} <span className="muted">${plan.demo_price_usd}/month demo price</span></p>
                  <p className="small muted">{planLimits(plan)}</p>
                </div>
                {id === billing.plan && <span className="small muted">Current plan</span>}
                {id && billing.actions.includes(id) && (
                  <button disabled={busy} onClick={() => void act(id, billing.version)} className="btn line">{id === billing.plan ? 'Keep' : 'Switch to'} {plan.name}</button>
                )}
              </li>
            );
          })}
        </ul>
        <div className="actions mt-2">
          {EVENT_BUTTONS.filter(([action]) => billing.actions.includes(action)).map(([action, label]) => (
            <button key={action} disabled={busy} onClick={() => void act(action, billing.version)} className="btn line">{label}</button>
          ))}
        </div>
        <p className="small muted mt-2">Moving to lower limits never deletes anything. You can still read, export and delete, but not add more until you are under the limit.</p>
        {billing.events.length > 0 && (
          <details>
            <summary><ChevronRight aria-hidden className="icon" />Recent simulated events</summary>
            <ol className="small muted">
              {billing.events.map(event => <li key={event.sequence}>{new Date(event.created_at * 1000).toLocaleString()} · {eventText(event, billing.plans)}</li>)}
            </ol>
          </details>
        )}
      </>}
    </section>
  );
}
