import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const code = ts.transpileModule(readFileSync(new URL('../src/lib/usage.ts', import.meta.url), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const sandbox = { exports: {}, require: () => ({}) };
vm.runInNewContext(code, sandbox);
const { usageRows, resetDate } = sandbox.exports;
const MB = 1024 * 1024;

test('usage is described against each limit, with warnings from 80%', () => {
  const rows = usageRows({ questions: { used: 1399, limit: 2000, resets_at: 0 }, documents: { used: 80, limit: 100 }, storage_bytes: { used: 500 * MB, limit: 500 * MB }, live: true });
  assert.deepEqual([...rows.map(row => `${row.text} ${row.state}`)], ['1,399 of 2,000 ok', '80 of 100 near', '500 of 500 MB full']);
});

test('a limit of zero is full, and the reset date is the UTC date', () => {
  const rows = usageRows({ questions: { used: 0, limit: 0, resets_at: 0 }, documents: { used: 0, limit: 1 }, storage_bytes: { used: 1.26 * MB, limit: 10 * MB }, live: true });
  assert.deepEqual([...rows.map(row => row.state)], ['full', 'ok', 'ok']);
  assert.equal(rows[2].text, '1.3 of 10 MB');
  assert.equal(resetDate(Date.UTC(2027, 0, 1) / 1000), '1 January 2027');
});
