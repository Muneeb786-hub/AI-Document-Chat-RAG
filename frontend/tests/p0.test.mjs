import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';
import * as jsxRuntime from 'react/jsx-runtime';
import { renderToStaticMarkup } from 'react-dom/server';
import ReactMarkdown from 'react-markdown';

function load(source, globals = {}) {
  const code = ts.transpileModule(readFileSync(new URL(source, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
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

const { markdownToHtml } = load('../src/lib/printMarkdown.tsx', { require: name => ({
  'react/jsx-runtime': jsxRuntime, 'react-markdown': { __esModule: true, default: ReactMarkdown }, 'react-dom/server': { renderToStaticMarkup },
})[name] });
const answers = load('../src/lib/answers.ts');
const loadExport = globals => load('../src/lib/export.ts', { require: name => name === '@/lib/answers' ? answers : { markdownToHtml }, ...globals });
async function printed(messages) {
  let html = '';
  const popup = { document: { open() {}, write(value) { html = value; }, close() {} }, focus() {}, print() {} };
  const { exportChatAsPDF } = loadExport({ window: { open: () => popup }, setTimeout() {} });
  assert.equal(await exportChatAsPDF(messages), true);
  return html;
}

test('print export escapes every untrusted field', async () => {
  const attack = '<img src=x onerror="alert(1)"> & <script>evil()</script>';
  const html = await printed([{ role: 'user', content: attack }, { role: 'assistant', content: attack, searchedFor: attack, citations: [{ label: attack, doc_name: attack, snippet: attack, page_number: attack }] }]);
  assert(!html.includes('<img'));
  assert(!html.includes('<script>'));
  assert.equal(html.split('&lt;img').length - 1, 8);
  assert(html.includes('&amp;'));
});

test('print export renders Markdown but nothing that can be opened, loaded or run', async () => {
  const content = '**Demo mode**\n\n[S1] a.pdf, page 1:\n\n```text\n**kept** as <b>typed</b>\n```\n\nFirst [S1].\nSecond [S2].\n\n'
    + '[click](javascript:alert(1)) [site](https://example.test/x) ![pixel](https://example.test/p.png)';
  const html = await printed([{ role: 'assistant', content }]);
  assert(html.includes('<strong>Demo mode</strong>'));
  assert(html.includes('**kept** as &lt;b&gt;typed&lt;/b&gt;'));
  assert(html.includes('First [S1].\nSecond [S2].'));
  assert(html.includes('site (https://example.test/x)') && html.includes('pixel (https://example.test/p.png)'));
  assert(!/<(a|img|b|script)[\s>]/.test(html) && !html.includes('javascript:') && !html.includes('**Demo'));
  assert(html.includes("default-src 'none'"));
});

test('a printed demo answer shows each passage once, in full, above its source', async () => {
  const snippet = '保存期間は30日です。 🙂\nمدة الاحتفاظ ٣٠ يومًا';
  const citation = { label: 'S1', doc_name: 'QA-日本語.pdf', page_number: 2, snippet, kind: 'quoted_excerpt', truncated_after: true };
  const heading = `**${answers.DEMO_NOTICE}**`;
  const html = await printed([{ id: 'welcome', role: 'assistant', content: 'Welcome text' }, { role: 'user', content: 'How long?' },
    { role: 'assistant', content: `${heading}\n\n[S1] QA-日本語.pdf, page 2:\n\n\`\`\`text\n${snippet}\n\`\`\``, citations: [citation] },
    { role: 'user', content: 'Moons of Mars?' }, { role: 'assistant', content: `${heading}\n\nNothing is quoted.`, citations: [] }]);
  assert.equal(html.split(snippet).length - 1, 1);
  assert(html.includes(`${snippet}…</blockquote><p class="source"><b>S1</b> <bdi>QA-日本語.pdf</bdi>, page 2</p>`));
  assert.equal(html.split(`<p class="muted">${answers.DEMO_NOTICE}</p>`).length - 1, 2);
  assert(html.includes('<p>Nothing is quoted.</p>') && html.includes('<meta charset="utf-8">') && !html.includes('Welcome text'));
});

test('a blocked print window is reported', async () => {
  assert.equal(await loadExport({ window: { open: () => null } }).exportChatAsPDF([{ role: 'user', content: 'x' }]), false);
});

test('file names read as plain text in the Markdown report', () => {
  const { generateMarkdownReport } = loadExport();
  const names = ['日本語 _draft_.pdf', '[x](https://example.test) *a*.pdf', 'my_notes (final).pdf'];
  const report = generateMarkdownReport([{ role: 'assistant', content: 'Answer', timestamp: 0, citations: names.map((doc_name, index) => ({ label: `S${index}`, doc_name, snippet: 'First *line*\n# <img src=x>', page_number: 1 })) }]);
  assert(report.includes('日本語 \\_draft\\_.pdf, \\[x\\](https://example.test) \\*a\\*.pdf, my_notes (final).pdf'));
  // A quotation of several lines stays inside its quotation, as plain text.
  assert(report.includes('  > "First \\*line\\*\n  > # \\<img src=x\\>"\n'));
  assert(report.includes('**[S1] \\[x\\](https://example.test) \\*a\\*.pdf (Page 1)**'));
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
  const { generateMarkdownReport } = loadExport();
  const report = generateMarkdownReport([{ role: 'assistant', timestamp: new Date().toISOString(), content: 'Finding [S4].', citations: [{ label: 'S4', doc_name: 'report.pdf', page_number: 2, snippet: 'Evidence', char_start: 10, char_end: 18, chunk_id: 'chunk', kind: 'answer_reference', score: 0 }] }]);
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

test('errors include only validated request references and tolerate malformed bodies', async () => {
  const { responseError } = load('../src/lib/api.ts');
  const id = 'a'.repeat(32);
  const error = await responseError(new Response(JSON.stringify({error:{message:'Upload failed.'}}), {status:500, headers:{'X-Request-ID':id}}));
  assert.equal(error.message, `Upload failed. Reference: ${id}.`);
  for (const value of ['private-token', '<script>attack</script>', 'x'.repeat(1000)]) {
    const result = await responseError(new Response('not json', {status:502, headers:{'X-Request-ID':value}}));
    assert.equal(result.message, 'The server could not complete this request (error 502). Try again.');
  }
  const malformed = await responseError(new Response(JSON.stringify({error:{message:{unexpected:true}}}), {status:500}));
  assert.equal(malformed.message, 'The server could not complete this request (error 500). Try again.');
});

test('source tabs wrap and support Home and End without trapping unrelated keys', () => {
  const { tabIndexForKey } = load('../src/lib/tabs.ts');
  assert.equal(tabIndexForKey('ArrowRight',3,4),0);
  assert.equal(tabIndexForKey('ArrowLeft',0,4),3);
  assert.equal(tabIndexForKey('Home',2,4),0);
  assert.equal(tabIndexForKey('End',1,4),3);
  assert.equal(tabIndexForKey('Tab',1,4),null);
  assert.equal(tabIndexForKey('Escape',1,4),null);
  assert.equal(tabIndexForKey('ArrowRight',0,0),null);
});


test('source inspector connects tabs to its panel and keyboard activation moves focus', () => {
  const changes = [];
  const focus = [false,false,false];
  const dependencies = {
    'react': { useEffect() {}, useRef: current => ({ current }), useState: initial => [initial, value => changes.push(value)] },
    'react/jsx-runtime': jsxRuntime,
    '@/lib/tabs': load('../src/lib/tabs.ts'),
    'lucide-react': new Proxy({}, { get: () => () => null }), '@/components/accounts/forms': { ErrorText: () => null },
    '@/lib/api': {}, '@/lib/citations': {}, '@/lib/utils': {},
  };
  const { DocumentViewer } = load('../src/components/documents/DocumentViewer.tsx', {
    require: name => { assert(name in dependencies, name); return dependencies[name]; },
  });
  const tree = DocumentViewer({ document:{id:'doc',status:'ready',original_filename:'report.pdf',page_count:1,chunk_count:1}, activeCitation:null });
  const nodes = [];
  function visit(node) {
    if (Array.isArray(node)) { node.forEach(visit); return; }
    if (!node || typeof node !== 'object' || !node.props) return;
    nodes.push(node); visit(node.props.children);
  }
  visit(tree);
  const tabs = nodes.filter(n => n.props.role === 'tab');
  const panel = nodes.find(n => n.props.role === 'tabpanel');
  assert.equal(tabs.length,3);
  for (const tab of tabs) assert(nodes.some(n => n.props.id === tab.props['aria-controls']));
  assert.equal(nodes.filter(n => n.props.role === 'tabpanel' && !n.props.hidden).length,1);
  assert.equal(tabs.filter(n => n.props.tabIndex === 0).length,1);
  assert.equal(tabs[0].props['aria-controls'],panel.props.id);
  assert.equal(panel.props['aria-labelledby'],tabs[0].props.id);
  let prevented = false;
  tabs[0].props.onKeyDown({key:'ArrowRight',preventDefault(){prevented=true;},currentTarget:{parentElement:{querySelectorAll(){return focus.map((_,index)=>({focus(){focus[index]=true;}}));}}}});
  assert(prevented); assert.equal(changes[0],'info'); assert.equal(focus[1],true);
  const html = renderToStaticMarkup(tree);
  assert(html.includes('role="tabpanel"')); assert(html.includes('aria-busy="true"'));
});


test('feedback transmits only a digest and document IDs and rejects failed saves', async () => {
  let captured;
  const api = load('../src/lib/api.ts', { crypto:webcrypto, TextEncoder,
    fetch:async (url, options)=>{captured={url,options};return new Response(JSON.stringify({rating:'up'}));} });
  api.setWorkspaceToken('synthetic-private-token');
  await api.saveFeedback('message-id','up','Synthetic answer with private content.',['document-id']);
  const payload=JSON.parse(captured.options.body);
  assert.equal(captured.options.method,'PUT');
  assert.match(payload.answer_sha256,/^[a-f0-9]{64}$/);
  assert.deepEqual(payload.document_ids,['document-id']);
  assert.equal(Object.keys(payload).length,3);
  assert.ok(!captured.options.body.includes('private content'));
  assert.equal(captured.options.headers.get('Authorization'),'Bearer synthetic-private-token');
  await api.saveFeedback('message-id',null,'unused',['document-id']);
  assert.equal(captured.options.method,'DELETE');
  const failed=load('../src/lib/api.ts',{crypto:webcrypto,TextEncoder,fetch:async()=>new Response('{"detail":"Unavailable"}',{status:503})});
  await assert.rejects(failed.saveFeedback('message-id','down','answer',['document-id']),/Unavailable/);
});
