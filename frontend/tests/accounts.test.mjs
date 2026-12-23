import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');
function load(path, modules = {}, globals = {}) {
  const code = ts.transpileModule(read(path), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  const sandbox = { exports: {}, process: { env: {} }, Headers, require: name => { assert(name in modules, name); return modules[name]; }, ...globals };
  vm.runInNewContext(code, sandbox);
  return sandbox.exports;
}
function server(status = 200) {
  const calls = [];
  const api = load('../src/lib/api.ts', {}, { fetch: async (url, init) => { calls.push({ url, ...init }); return new Response('{}', { status }); } });
  return { api, calls };
}

test('token mode sends no cookies or account headers', async () => {
  const { api, calls } = server();
  api.setWorkspaceToken('synthetic-token');
  api.setActiveWorkspace('w1');
  await api.fetchDocuments();
  assert.equal(calls[0].credentials, undefined);
  assert.equal(calls[0].headers.get('Authorization'), 'Bearer synthetic-token');
  assert.equal(calls[0].headers.get('X-Workspace-ID'), null);
  assert.equal(calls[0].headers.get('X-Requested-With'), null);
});

test('accounts mode names the workspace and drops any token', async () => {
  const { api, calls } = server();
  api.setWorkspaceToken('synthetic-token');
  api.enableAccounts();
  api.setActiveWorkspace('w1');
  await api.fetchDocuments();
  assert.equal(calls[0].credentials, 'include');
  assert.equal(calls[0].headers.get('Authorization'), null);
  assert.equal(calls[0].headers.get('X-Workspace-ID'), 'w1');
  assert.equal(calls[0].headers.get('X-Requested-With'), 'document-chat');
});

test('an ended session is reported once per refused request, except while signing in', async () => {
  const { api } = server(401);
  let ended = 0;
  api.enableAccounts();
  api.onSessionEnded(() => { ended += 1; });
  await api.workspaceFetch('/api/v1/auth/sign-in', { method: 'POST' });
  await api.workspaceFetch('/api/v1/auth/me');
  assert.equal(ended, 0);
  await api.workspaceFetch('/api/v1/documents');
  assert.equal(ended, 1);
});

const storage = value => ({ sessionStorage: { getItem: () => value, setItem() {} } });
test('a remembered workspace is used only while the person still belongs to it', () => {
  const workspaces = [{ id: 'a' }, { id: 'b' }];
  const choose = value => load('../src/lib/accounts.ts', { './api': {} }, storage(value)).chooseWorkspace;
  assert.equal(choose('b')(workspaces).id, 'b');
  assert.equal(choose('gone')(workspaces).id, 'a');
  assert.equal(choose('b')([]), null);
});

test('password rules match the server', () => {
  const { passwordProblem, PASSWORD_MIN, PASSWORD_MAX } = load('../src/lib/accounts.ts', { './api': {} }, storage(null));
  const limits = read('../../backend/app/core/passwords.py').match(/MIN_LENGTH, MAX_LENGTH = (\d+), (\d+)/);
  assert.deepEqual([PASSWORD_MIN, PASSWORD_MAX], [Number(limits[1]), Number(limits[2])]);
  assert.match(passwordProblem('short', 'short'), /at least 15/);
  assert.match(passwordProblem('x'.repeat(129), 'x'.repeat(129)), /at most 128/);
  assert.match(passwordProblem('fifteen letters', 'fifteen lettersx'), /do not match/);
  assert.equal(passwordProblem('fifteen letters', 'fifteen letters'), null);
});

test('the one-time token leaves the address bar as soon as it is read', () => {
  const window = { location: { hash: '#token=abc_-1', pathname: '/invite' }, history: { replaceState: (_a, _b, path) => { window.replaced = path; window.location.hash = ''; } } };
  const { takeLinkToken } = load('../src/lib/linkToken.ts', { react: {} }, { window, decodeURIComponent });
  assert.equal(takeLinkToken(), 'abc_-1');
  assert.equal(window.replaced, '/invite');
  assert.equal(takeLinkToken(), 'abc_-1');
});
