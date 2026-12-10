import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

function load(source, globals = {}) {
  const code = ts.transpileModule(readFileSync(new URL(source, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const sandbox = { exports: {}, process: { env: {} }, console, TextDecoder, Headers, Response, FormData, Blob, URL, ...globals };
  vm.runInNewContext(code, sandbox);
  return sandbox.exports;
}

function stream(parts) {
  const encoder = new TextEncoder();
  return new ReadableStream({ start(controller) { parts.forEach(part => controller.enqueue(encoder.encode(part))); controller.close(); } });
}

test('SSE survives every byte boundary including UTF-8 and CRLF', async () => {
  const { readSSE } = load('../src/lib/sse.ts');
  const wire = 'data: {"token":"héllo"}\r\n\r\ndata: [DONE]\r\n\r\n';
  const bytes = new TextEncoder().encode(wire);
  const body = new ReadableStream({ start(controller) { for (const byte of bytes) controller.enqueue(Uint8Array.of(byte)); controller.close(); } });
  const events = [];
  for await (const event of readSSE(body)) events.push(event);
  assert.deepEqual(events, ['{"token":"héllo"}', '[DONE]']);
});

test('SSE truncated JSON is an error, never answer text', async () => {
  const { readSSE } = load('../src/lib/sse.ts');
  await assert.rejects(async () => { for await (const event of readSSE(stream(['data: {"token":"partial']))) { assert.equal(typeof event, 'string'); } }, /incomplete/);
});

test('print export escapes every untrusted field', () => {
  let html = '';
  const popup = { document: { open() {}, write(value) { html = value; }, close() {} }, focus() {}, print() {} };
  const { exportChatAsPDF } = load('../src/lib/export.ts', { window: { open: () => popup }, setTimeout() {} });
  const attack = '<img src=x onerror="alert(1)"> & <script>evil()</script>';
  exportChatAsPDF([{ role: 'assistant', content: attack, citations: [{ doc_name: attack, snippet: attack, page_number: 1 }] }], [{ original_filename: attack }]);
  assert(!html.includes('<img'));
  assert(!html.includes('<script>'));
  assert.equal(html.split('&lt;img').length - 1, 4);
  assert(html.includes('&amp;'));
});

test('API requests carry memory token and failed uploads/deletes reject', async () => {
  const requests = [];
  const api = load('../src/lib/api.ts', { fetch: async (url, init) => {
    requests.push({ url, init });
    return new Response(JSON.stringify({ error: { message: 'Storage failed.' } }), { status: 502 });
  } });
  api.setWorkspaceToken('test-memory-token');
  await assert.rejects(api.uploadPdf(new File(['x'], 'source.pdf')), /Storage failed/);
  await assert.rejects(api.deleteDocumentApi('doc'), /Storage failed/);
  assert.equal(requests[0].init.headers.get('Authorization'), 'Bearer test-memory-token');
  assert(!requests[0].url.includes('test-memory-token'));
  api.setWorkspaceToken('');
  await assert.rejects(api.fetchDocuments(), /Storage failed/);
  assert.equal(requests[2].init.headers.get('Authorization'), null);
});

test('invalid workspace token is surfaced to the login form', async () => {
  const api = load('../src/lib/api.ts', { fetch: async () => new Response(JSON.stringify({ detail: 'A valid workspace access token is required.' }), { status: 401 }) });
  await assert.rejects(api.fetchWorkspaceSession(), /valid workspace access token/);
});


test('ingestion retry keeps authorization and surfaces failures without a replacement document', async () => {
  const calls = [];
  const api = load('../src/lib/api.ts', { fetch: async (url, init) => {
    calls.push({ url, init });
    return new Response(JSON.stringify({ error: { message: 'Ingestion could not complete.' } }), { status: 503 });
  } });
  api.setWorkspaceToken('test-workspace');
  await assert.rejects(api.retryDocumentApi('doc-id'), /Ingestion could not complete/);
  assert(calls[0].url.endsWith('/api/v1/documents/doc-id/retry'));
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].init.headers.get('Authorization'), 'Bearer test-workspace');
});

test('citation highlighting uses exact code-point offsets after emoji and repeated text', () => {
  const { citationHighlight } = load('../src/lib/citations.ts');
  const chunk = { chunk_id: 'chunk', doc_id: 'doc', page_number: 2, chunking_version: 'page-spans-v2', content: '🙂 same café same', char_start: 10, char_end: 26 };
  const source = { chunk_id: 'chunk', doc_id: 'doc', page_number: 2, offset_basis: 'extracted_page_text', char_start: 22, char_end: 26, snippet: 'same' };
  const highlight = citationHighlight(chunk, source);
  assert.equal(highlight?.before, '🙂 same café ');
  assert.equal(highlight?.match, 'same');
  assert.equal(highlight?.after, '');
});

test('stale or mismatched references never highlight a guessed substring', () => {
  const { citationHighlight } = load('../src/lib/citations.ts');
  const chunk = { chunk_id: 'chunk', doc_id: 'doc', page_number: 1, chunking_version: 'page-spans-v2', content: 'source text', char_start: 0, char_end: 11 };
  const valid = { chunk_id: 'chunk', doc_id: 'doc', page_number: 1, offset_basis: 'extracted_page_text', char_start: 0, char_end: 6, snippet: 'source' };
  assert.equal(citationHighlight(chunk, valid)?.match, 'source');
  for (const change of [{ doc_id: 'other' }, { page_number: 2 }, { chunk_id: 'old' }, { char_start: 7 }, { char_end: 100 }, { snippet: 'invented' }]) {
    assert.equal(citationHighlight(chunk, { ...valid, ...change }), null);
  }
  assert.equal(citationHighlight({ ...chunk, chunking_version: undefined }, valid), null);
});

test('exports preserve source labels and provenance instead of renumbering used references', () => {
  const { generateMarkdownReport } = load('../src/lib/export.ts');
  const report = generateMarkdownReport([{ role: 'assistant', timestamp: new Date().toISOString(), content: 'Finding [S4].', citations: [{ label: 'S4', doc_name: 'report.pdf', page_number: 2, snippet: 'Evidence', char_start: 10, char_end: 18, chunk_id: 'chunk', kind: 'answer_reference', score: 0 }] }], []);
  assert(report.includes('**[S4] report.pdf'));
  assert(report.includes('10:18; chunk: chunk; reference type: answer_reference'));
  assert(report.includes('Cosine similarity: 0.000'));
});

test('explicit rebuild opts into force without putting credentials in the URL', async () => {
  let request;
  const api = load('../src/lib/api.ts', { fetch: async (url, init) => {
    request = { url, init };
    return new Response(JSON.stringify({ document: { id: 'doc-id', status: 'ready' } }));
  } });
  api.setWorkspaceToken('memory-token');
  assert.equal((await api.retryDocumentApi('doc-id', true)).id, 'doc-id');
  assert(request.url.endsWith('/doc-id/retry?force=true'));
  assert(!request.url.includes('memory-token'));
  assert.equal(request.init.headers.get('Authorization'), 'Bearer memory-token');
});
