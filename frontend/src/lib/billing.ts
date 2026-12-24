import { request } from './api';

type PlanId = 'pro' | 'team';
export type BillingAction = PlanId | 'cancel' | 'payment_failed' | 'payment_succeeded' | 'period_ended';
/** id is null for what the workspace has without a subscription. */
export interface Plan { id: PlanId | null; name: string; demo_price_usd: number; questions: number; documents: number; storage_mb: number }
export interface BillingEvent { sequence: number; type: string; plan: PlanId | null; renews_as: PlanId | null; created_at: number }
export interface Billing {
  version: number; plan: PlanId | null; status: 'none' | 'active' | 'past_due' | 'ended'; renews_as: PlanId | null;
  current: string; plans: Plan[]; actions: BillingAction[]; events: BillingEvent[];
}

export const fetchBilling = () => request<Billing>('/api/v1/workspace/billing');
/** The version makes a repeated or outdated request fail instead of applying twice. */
export const simulateBilling = (action: BillingAction, version: number) => request<Billing>('/api/v1/workspace/billing', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, version }),
});

export const planLimits = (plan: Plan) =>
  `${plan.questions.toLocaleString('en')} questions a month, ${plan.documents.toLocaleString('en')} documents, ${plan.storage_mb.toLocaleString('en')} MB`;
const nameOf = (plans: Plan[], id: PlanId | null) => plans.find(plan => plan.id === id)?.name ?? '';

/** What happens next, in one sentence. */
export function billingStatus({ plan, status, renews_as, plans }: Billing): string {
  const base = nameOf(plans, null);
  if (!plan) return status === 'ended' ? `The simulated subscription ended. The workspace is back on ${base}.` : 'No simulated subscription.';
  if (status === 'past_due') return `The simulated payment failed. ${nameOf(plans, plan)} stays until the billing period ends, then the workspace returns to ${base}.`;
  if (!renews_as) return `Cancelled. ${nameOf(plans, plan)} stays until the simulated billing period ends, then the workspace returns to ${base}.`;
  if (renews_as !== plan) return `${nameOf(plans, plan)} changes to ${nameOf(plans, renews_as)} when the simulated billing period ends.`;
  return `${nameOf(plans, plan)} renews when the simulated billing period ends.`;
}

const EVENTS: Record<string, string> = {
  subscription_started: 'Subscription started', subscription_upgraded: 'Upgraded', downgrade_scheduled: 'Downgrade scheduled',
  renewal_resumed: 'Renewal resumed', cancellation_scheduled: 'Cancellation scheduled', payment_failed: 'Payment failed',
  payment_succeeded: 'Payment succeeded', subscription_renewed: 'Renewed for another period', subscription_ended: 'Subscription ended',
};
export function eventText(event: BillingEvent, plans: Plan[]): string {
  const plan = event.type === 'downgrade_scheduled' ? event.renews_as : event.plan;
  return `${EVENTS[event.type] ?? 'Plan changed'}${plan ? `: ${nameOf(plans, plan)}` : ''}`;
}
