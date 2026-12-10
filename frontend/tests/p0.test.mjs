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
