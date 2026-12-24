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
  assert.deepEqual(Array.from(mixed.refused), ['notes.txt: Only PDF files can be added.', 'big.pdf: This file is larger than the 25 MB limit.']);
  assert.deepEqual(Array.from(checkFiles([file('notes.txt')]).refused), ['Only PDF files can be added.']);
});

test('comparison and extraction send the threshold chosen in Settings', async () => {
  let body;
  const api = load('../src/lib/api.ts', { crypto: { randomUUID: () => 'key' }, fetch: async (_url, init) => { body = JSON.parse(init.body); return new Response('{}'); } });
  await api.compareDocumentsApi(['a', 'b'], 'Backups', 0);
  assert.deepEqual(body, { document_ids: ['a', 'b'], comparison_topic: 'Backups', top_k_per_doc: 3, score_threshold: 0 });
  await api.extractStructuredData('Metrics', ['a'], 0.35);
  assert.deepEqual(body, { query: 'Metrics', document_ids: ['a'], top_k: 4, score_threshold: 0.35, schema_type: 'general_metrics' });
});

test('a quoted answer is shown as passages only when every quotation is in its text', () => {
  const { quotedPassages, turns } = load('../src/lib/answers.ts');
  const citation = { kind: 'quoted_excerpt', snippet: 'Kept for 30 days.' };
  const answer = { id: 'a', role: 'assistant', content: '[S1] policy.pdf\n```text\nKept for 30 days.\n```', citations: [citation] };
  assert.equal(quotedPassages(answer), answer.citations);
  for (const change of [{ content: 'Kept for 14 days.' }, { citations: [] }, { error: true }, { isStreaming: true }, { citations: [citation, { ...citation, kind: 'answer_reference' }] }]) {
    assert.equal(quotedPassages({ ...answer, ...change }), null);
  }
  const ask = id => ({ id, role: 'user', content: id });
  const shown = turns([{ id: 'welcome', role: 'assistant' }, ask('q1'), answer, ask('q2')]);
  assert.deepEqual(Array.from(shown, turn => [turn.question?.id, turn.answer?.id]), [['q1', 'a'], ['q2', undefined]]);
});

test('every demo answer starts with the same notice, whether passages were found or not', () => {
  const { DEMO_NOTICE, demoText } = load('../src/lib/answers.ts');
  const service = readFileSync(new URL('../../backend/app/services/rag_service.py', import.meta.url), 'utf8');
  assert.equal(service.match(/DEMO_HEADING = "(.+)"/)[1], `**${DEMO_NOTICE}**`);
  const nothing = service.match(/DEMO_NO_MATCH = "(.+)"/)[1];
  assert.equal(demoText({ content: `**${DEMO_NOTICE}**\n\n${nothing}` }), nothing);
  // Conversations saved before the wording changed read the same.
  assert.equal(demoText({ content: `**Demo mode — retrieved excerpts only; no AI answer was generated.**\n\n${nothing}` }), nothing);
  assert.equal(demoText({ content: 'Kept for 30 days. [S1]' }), null);
  assert.equal(demoText({ content: `**${DEMO_NOTICE}**\n\nPartial`, error: true }), null);
});

test('request IDs are separated from messages, also when several files failed', () => {
  const { splitReferences } = load('../src/lib/errors.ts');
  const [a, b] = ['a'.repeat(32), 'b'.repeat(32)];
  const split = text => { const { message, references } = splitReferences(text); return [message, Array.from(references)]; };
  assert.deepEqual(split(`one.pdf: Damaged. Reference: ${a}.\ntwo.pdf: Too large.\nthree.pdf: Damaged. Reference: ${b}.`),
    ['one.pdf: Damaged.\ntwo.pdf: Too large.\nthree.pdf: Damaged.', [a, b]]);
  assert.deepEqual(split('Reference: the manual.'), ['Reference: the manual.', []]);
});

test('an unreachable server is explained, and a stopped question stays a stop', async () => {
  const api = load('../src/lib/api.ts', { fetch: async () => { throw new TypeError('Failed to fetch'); } });
  await assert.rejects(api.fetchDocuments(), /^Error: The server could not be reached\. Check your connection and try again\.$/);
  await assert.rejects(api.workspaceFetch('/x', { signal: { aborted: true } }), /Failed to fetch/);
});

test('a shortened file name keeps its last words and never loses a character', () => {
  const { splitName } = load('../src/lib/fileName.ts');
  const end = name => splitName(name)[1];
  assert.equal(end('Security policy for all subsidiaries (final) v3.2.pdf'), ' v3.2.pdf');
  assert.equal(end('supplier_agreement_2026_annex_B.pdf'), 'annex_B.pdf');
  for (const name of ['a', 'a.pdf', '日本語の契約書類一覧.pdf', '👩‍💻👩‍💻.pdf', 'averyveryveryverylongnamewithoutanybreaks.pdf', '']) assert.equal(splitName(name).join(''), name);
});
