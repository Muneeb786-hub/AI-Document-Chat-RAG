import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

function load(path, globals = {}) {
  const code = ts.transpileModule(readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const sandbox = { exports: {}, process: { env: {} }, Headers, Response, ...globals };
  vm.runInNewContext(code, sandbox);
  return sandbox.exports;
}

test('dictated words replace their earlier versions and follow the typed text', () => {
  const { withDictation } = load('../src/lib/dictation.ts');
  const heard = (...parts) => parts.map(transcript => [{ transcript }]);
  let text = '';
  for (const words of ['how', 'how long', 'how long are backups kept']) text = withDictation('', heard(words));
  assert.equal(text, 'how long are backups kept');
  assert.equal(withDictation('For Lyra: ', heard('how long', ' are backups kept')), 'For Lyra: how long are backups kept');
  assert.equal(withDictation('Typed only', []), 'Typed only');
});

test('every chosen file is accepted or refused by name', () => {
  const { checkFiles } = load('../src/lib/uploads.ts');
  const file = (name, size = 1, type = '') => ({ name, size, type });
  const mixed = checkFiles([file('a.pdf'), file('notes.txt'), file('B.PDF'), file('big.pdf', 25 * 1024 * 1024 + 1)]);
  assert.deepEqual(Array.from(mixed.accepted, item => item.name), ['a.pdf', 'B.PDF']);
  assert.deepEqual(Array.from(mixed.refused), ['notes.txt: Only PDF documents are supported for ingestion.', 'big.pdf: File size exceeds the 25MB limit.']);
  assert.deepEqual(Array.from(checkFiles([file('notes.txt')]).refused), ['Only PDF documents are supported for ingestion.']);
});

test('comparison and extraction send the threshold chosen in Settings', async () => {
  let body;
  const api = load('../src/lib/api.ts', { crypto: { randomUUID: () => 'key' }, fetch: async (_url, init) => { body = JSON.parse(init.body); return new Response('{}'); } });
  await api.compareDocumentsApi(['a', 'b'], 'Backups', 0);
  assert.deepEqual(body, { document_ids: ['a', 'b'], comparison_topic: 'Backups', top_k_per_doc: 3, score_threshold: 0 });
  await api.extractStructuredData('Metrics', ['a'], 0.35);
  assert.deepEqual(body, { query: 'Metrics', document_ids: ['a'], top_k: 4, score_threshold: 0.35, schema_type: 'general_metrics' });
});
