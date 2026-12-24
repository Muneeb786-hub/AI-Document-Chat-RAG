import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';
import * as jsxRuntime from 'react/jsx-runtime';
import { renderToStaticMarkup } from 'react-dom/server';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');
function load(path, modules = {}) {
  const code = ts.transpileModule(read(path), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const sandbox = { exports: {}, require: name => { assert(name in modules, name); return modules[name]; } };
  vm.runInNewContext(code, sandbox);
  return sandbox.exports;
}
const selection = load('../src/lib/selection.ts');
const { MAX_SELECTED_DOCUMENTS: MAX, MAX_COMPARED_DOCUMENTS: MAX_COMPARE, EMPTY_SELECTION } = selection;
const docs = (count, extra = {}) => Array.from({ length: count }, (_, i) => ({ id: `d${i}`, original_filename: `file-${i}.pdf`,
  filename: `file-${i}.pdf`, status: 'ready', searchable: true, page_count: 1, chunk_count: 1, file_size_bytes: 1, created_at: '', ...extra }));
const ids = value => Array.from(value.ids);

test('frontend limits equal the backend request limits', () => {
  const schema = read('../../backend/app/models/schemas.py');
  for (const [name, value] of [['MAX_SELECTED_DOCUMENTS', MAX], ['MAX_COMPARED_DOCUMENTS', MAX_COMPARE]]) {
    assert.equal(Number(schema.match(new RegExp(`^${name} = (\\d+)$`, 'm'))?.[1]), value, name);
  }
});

test('toggling stops at the limit with an explanation and deselecting frees a place', () => {
  let current = EMPTY_SELECTION;
  for (const doc of docs(MAX)) current = selection.toggleSelection(current, doc.id);
  assert.equal(current.ids.length, MAX); assert.equal(current.notice, null);
  const blocked = selection.toggleSelection(current, 'extra');
  assert.deepEqual(ids(blocked), ids(current)); assert.match(blocked.notice, /up to 20 documents/);
  const freed = selection.toggleSelection(blocked, 'd0');
  assert.equal(freed.ids.length, MAX - 1); assert.equal(freed.notice, null);
  assert(ids(selection.toggleSelection(freed, 'extra')).includes('extra'));
});

test('select all keeps valid small selections, skips unsearchable files, and explains truncation', () => {
  const small = [...docs(3), { ...docs(1)[0], id: 'stale', searchable: false }];
  const all = selection.selectAll(EMPTY_SELECTION, small);
  assert.deepEqual(ids(all), ['d0', 'd1', 'd2']); assert.equal(all.notice, null);
  assert.equal(selection.selectAll(EMPTY_SELECTION, docs(MAX)).notice, null);
  const capped = selection.selectAll({ ids: ['d24'], notice: null }, docs(MAX + 5));
  assert.equal(capped.ids.length, MAX); assert(ids(capped).includes('d24'));
  assert.equal(new Set(ids(capped)).size, MAX); assert.match(capped.notice, /20 of 25/);
});

test('an upload at the limit is reported as saved but not selected', () => {
  const [added] = docs(1).map(doc => ({ ...doc, id: 'new', original_filename: 'new.pdf' }));
  assert.deepEqual(ids(selection.selectAdded(EMPTY_SELECTION, added)), ['new']);
  const full = selection.selectAll(EMPTY_SELECTION, docs(MAX));
  const result = selection.selectAdded(full, added);
  assert.equal(result.ids.length, MAX); assert(!ids(result).includes('new'));
  assert.match(result.notice, /"new\.pdf" is saved but not selected/);
  assert.equal(selection.selectAdded(full, docs(1)[0]), full);
});

test('deleting or losing a selected document clears an outdated notice', () => {
  const full = { ids: docs(MAX).map(doc => doc.id), notice: 'limit' };
  assert.equal(selection.removeFromSelection(full, 'd3').notice, null);
  assert.equal(selection.removeFromSelection(full, 'other'), full);
  assert.equal(selection.pruneSelection(full, docs(MAX)), full);
  const pruned = selection.pruneSelection(full, docs(MAX - 1));
  assert.equal(pruned.ids.length, MAX - 1); assert.equal(pruned.notice, null);
});

function renderList(selectedCount, total = 25) {
  const icon = () => null;
  const { DocumentsPanel } = load('../src/components/documents/DocumentsPanel.tsx', {
    react: { useState: value => [value, () => {}], useRef: value => ({ current: value }), useEffect() {} }, 'react/jsx-runtime': jsxRuntime,
    'lucide-react': new Proxy({}, { get: () => icon }), '@/lib/selection': selection, '@/components/common/ModalFrame': { ModalFrame: () => null, DialogHead: () => null },
    '@/components/common/Menu': { Menu: () => null }, '@/components/common/FileName': { FileName: ({ children }) => children },
    '@/components/accounts/forms': { ErrorText: () => null }, './AddPdfs': { AddPdfs: () => null },
    '@/lib/utils': { formatBytes: String, formatTimeAgo: String },
  });
  const documents = docs(total);
  return renderToStaticMarkup(DocumentsPanel({ canWrite: true, library: { documents, uploadingFiles: [], listState: 'ready', selectionNotice: null,
    selectedDocIds: documents.slice(0, selectedCount).map(doc => doc.id) }, onCompare() {} }));
}
const compareButton = html => html.match(/<button(?:(?!<button)[\s\S])*?Compare \d+ documents/)[0];

test('comparison is available through its own limit and explained above it', () => {
  const allowed = renderList(MAX_COMPARE);
  assert.doesNotMatch(compareButton(allowed), / disabled=""/); assert(!allowed.includes('Compare supports'));
  const blocked = renderList(MAX_COMPARE + 1);
  assert.match(compareButton(blocked), / disabled=""/);
  assert(blocked.includes('Compare supports up to 10 documents. Deselect 1 to compare.'));
  assert(blocked.includes('11 of 25 selected'));
  assert(blocked.includes('You can ask about up to 20 at a time.'));
  // A small library is never counted against the limit.
  const small = renderList(1, 3);
  assert(small.includes('1 of 3 selected')); assert(!small.includes('20'));
});

test('unselected documents are marked unavailable only when the selection is full', () => {
  assert(!renderList(MAX - 1).includes('aria-disabled'));
  assert.equal(renderList(MAX).split('aria-disabled="true"').length - 1, 5);
});
