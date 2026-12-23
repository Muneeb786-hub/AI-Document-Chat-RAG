import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const code = ts.transpileModule(readFileSync(new URL('../src/lib/billing.ts', import.meta.url), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const sent = [];
const sandbox = { exports: {}, require: () => ({ request: (path, init) => { sent.push([path, init]); } }) };
vm.runInNewContext(code, sandbox);
const { billingStatus, eventText, planLimits, simulateBilling } = sandbox.exports;
const plans = [
  { id: null, name: 'Original limits', demo_price_usd: 0, questions: 500, documents: 100, storage_mb: 500 },
  { id: 'pro', name: 'Pro', demo_price_usd: 15, questions: 500, documents: 100, storage_mb: 500 },
  { id: 'team', name: 'Team', demo_price_usd: 39, questions: 2000, documents: 400, storage_mb: 2000 },
];
const status = (plan, state, renews_as) => billingStatus({ plan, status: state, renews_as, plans });

test('the status says what happens next and that it is simulated', () => {
  assert.equal(status(null, 'none', null), 'No simulated subscription.');
  assert.match(status(null, 'ended', null), /simulated subscription ended.*Original limits/);
  assert.match(status('team', 'active', 'team'), /^Team renews when the simulated/);
  assert.match(status('team', 'active', 'pro'), /^Team changes to Pro when/);
  assert.match(status('pro', 'active', null), /^Cancelled\. Pro stays.*Original limits/);
  assert.match(status('pro', 'past_due', 'pro'), /simulated payment failed\. Pro stays/);
});

test('events and limits read as plain text', () => {
  assert.equal(eventText({ type: 'downgrade_scheduled', plan: 'team', renews_as: 'pro' }, plans), 'Downgrade scheduled: Pro');
  assert.equal(eventText({ type: 'subscription_ended', plan: null, renews_as: null }, plans), 'Subscription ended');
  assert.equal(planLimits(plans[2]), '2,000 questions a month, 400 documents, 2,000 MB');
});

test('a change sends only the action and the version the admin saw', () => {
  simulateBilling('team', 4);
  const [[path, init]] = sent;
  assert.equal(path, '/api/v1/workspace/billing');
  assert.deepEqual(JSON.parse(init.body), { action: 'team', version: 4 });
});
