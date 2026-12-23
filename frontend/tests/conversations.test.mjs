import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const code = ts.transpileModule(readFileSync(new URL('../src/lib/conversations.ts', import.meta.url), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const sandbox = { exports: {}, require: () => ({}) };
vm.runInNewContext(code, sandbox);
const { savedMessages, ERASED_ANSWER } = sandbox.exports;
const turn = { id: 't1', question: 'Retention?', searched_for: null, answer: '14 days [S1]', sources: [{ id: 'c', doc_id: 'd' }], selected_documents: ['d'], mode: 'demo', created_at: 0, rating: 'up' };

test('a saved answer keeps its sources, rating and feedback identity', () => {
  const [question, answer] = savedMessages({ id: 'c1', title: '', created_at: 0, updated_at: 0, turns: [turn] });
  assert.equal(question.content, 'Retention?');
  assert.notEqual(question.id, answer.id);
  assert.deepEqual({ ...answer }, { id: 't1', role: 'assistant', content: '14 days [S1]', timestamp: '1970-01-01T00:00:00.000Z',
    citations: turn.sources, feedbackDocumentIds: ['d'], rating: 'up' });
});

test('an erased answer says why and cannot be rated or inspected', () => {
  const answer = savedMessages({ id: 'c1', title: '', created_at: 0, updated_at: 0, turns: [{ ...turn, answer: null, sources: [] }] })[1];
  assert.equal(answer.content, ERASED_ANSWER);
  assert.equal(answer.citations, undefined);
  assert.equal(answer.feedbackDocumentIds, undefined);
});
