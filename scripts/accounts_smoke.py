"""Disposable containers only: migrate two personal corpora to accounts and check them through the real API.

Writes the second owner's activation link to the given file for the browser flows in frontend/e2e/accounts.spec.ts.
"""
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

from private_smoke import BASE, TOKENS, denied, personal_environment, upload

ORIGIN = 'http://localhost:3002'
PEOPLE = {'alice': 'alice@example.test', 'bob': 'admin@example.test'}
PASSWORD = 'synthetic container lantern 58'
COMPOSE = ['docker', 'compose']
# The snapshot lives only in this throwaway container. A real migration must keep it: see docs/deployment.md.
MIGRATE = f'''set -e; umask 077; mkdir /tmp/work; cat > /tmp/work/mapping.json
python -m operations.snapshot backup --vectors /app/data/chroma_db/demo --uploads /app/data/uploads/demo --snapshot /tmp/work/snapshot >&2
python -m operations.accounts migrate --vectors /app/data/chroma_db/demo --mapping /tmp/work/mapping.json \
  --snapshot /tmp/work/snapshot --links-output /tmp/work/links.tsv --app-url {ORIGIN} >&2
cat /tmp/work/links.tsv'''


def call(path, data=None, method='GET', cookie='', workspace=''):
    headers = {'Content-Type': 'application/json', 'Origin': ORIGIN, 'X-Requested-With': 'document-chat'}
    headers |= {'Cookie': cookie} if cookie else {}
    headers |= {'X-Workspace-ID': workspace} if workspace else {}
    body = None if data is None else json.dumps(data).encode()
    return urllib.request.urlopen(urllib.request.Request(BASE + path, data=body, headers=headers, method=method), timeout=60)


def refused(code, *arguments, **options):
    try:
        call(*arguments, **options).close()
    except urllib.error.HTTPError as error:
        assert error.code == code, f'Expected {code}, got {error.code}'
    else:
        raise AssertionError('A request that must be refused succeeded')


def main():
    disposable = os.environ.get('GITHUB_ACTIONS') == 'true' or os.environ.get('COMPOSE_PROJECT_NAME', '').startswith('accounts-smoke-')
    assert disposable and os.environ.get('APP_MODE') == 'demo', 'Run only against disposable demo containers'
    output = Path(sys.argv[1])
    subprocess.run(COMPOSE + ['up', '-d', '--wait', '--wait-timeout', '180'], env=personal_environment(), check=True)
    documents = {owner: upload(owner) for owner in TOKENS}

    environment = os.environ | {'ACCESS_MODE': 'accounts', 'SIMULATED_BILLING': 'true', 'WORKSPACE_ACCESS_TOKEN': '', 'USER_CREDENTIALS': '', 'OPENAI_API_KEY': ''}
    subprocess.run(COMPOSE + ['stop', 'backend'], env=environment, check=True)
    links = subprocess.run(COMPOSE + ['run', '--rm', '--no-deps', '-T', 'backend', 'sh', '-c', MIGRATE], env=environment,
                           input=json.dumps(PEOPLE), stdout=subprocess.PIPE, text=True, check=True).stdout
    links = dict(line.split('\t') for line in links.splitlines())
    subprocess.run(COMPOSE + ['up', '-d', '--wait', '--wait-timeout', '180'], env=environment, check=True)

    denied('/documents', TOKENS['alice'], 401)
    link = links[PEOPLE['alice']].split('#token=')[1]
    call('/auth/activate', {'token': link, 'password': PASSWORD}, 'POST').close()
    refused(400, '/auth/activate', {'token': link, 'password': PASSWORD}, 'POST')
    with call('/auth/sign-in', {'email': PEOPLE['alice'], 'password': PASSWORD}, 'POST') as response:
        raw = response.headers['Set-Cookie']
    assert all(part in raw for part in ('__Host-session=', 'HttpOnly', 'Secure', 'SameSite=lax')), 'Unsafe session cookie'
    cookie = '; '.join(f'{name}={morsel.value}' for name, morsel in SimpleCookie(raw).items())

    with call('/auth/me', cookie=cookie) as response:
        workspace, = json.load(response)['workspaces']
    assert workspace['role'] == 'admin'
    member = {'cookie': cookie, 'workspace': workspace['id']}
    question = {'query': 'private backups', 'score_threshold': 0, 'document_ids': [documents['alice']['id']]}
    with call('/chat/stream', question | {'conversation_id': 'new'}, 'POST', **member) as response:
        events = [json.loads(line[6:]) for line in response.read().decode().splitlines() if line.startswith('data: {')]
    saved, = [event['saved'] for event in events if 'saved' in event]
    shown, = [event['token'] for event in events if 'token' in event]

    # Migrated workspaces keep the server's limits until an admin starts a simulated subscription.
    def usage():
        with call('/workspace/usage', **member) as response:
            body = json.load(response)
        return body['simulated_plan'], body['questions']['limit'], body['documents']['limit'], body['documents']['used'], body['storage_bytes']['used'] > 0
    assert usage() == ('Original limits', 500, 100, 1, True)
    call('/workspace/billing', {'action': 'team', 'version': 0}, 'POST', **member).close()
    refused(409, '/workspace/billing', {'action': 'team', 'version': 0}, 'POST', **member)

    # The session, the plan, the documents and the saved conversation must survive a restart.
    subprocess.run(COMPOSE + ['restart', 'backend'], env=environment, check=True)
    subprocess.run(COMPOSE + ['up', '-d', '--wait', '--wait-timeout', '180'], env=environment, check=True)
    def saved_answer():
        with call(f"/conversations/{saved['conversation_id']}", **member) as response:
            turn, = json.load(response)['turns']
        return turn['answer']
    assert saved_answer() == shown, 'The saved answer differs from the one shown'
    with call('/documents', **member) as response:
        rows = json.load(response)['documents']
    assert [(row['id'], row['content_sha256']) for row in rows] == [(documents['alice']['id'], documents['alice']['content_sha256'])]
    assert usage() == ('Team', 2000, 400, 1, True)
    call('/workspace/billing', {'action': 'cancel', 'version': 1}, 'POST', **member).close()
    call('/workspace/billing', {'action': 'period_ended', 'version': 2}, 'POST', **member).close()
    assert usage() == ('Original limits', 500, 100, 1, True)
    query = {'query': 'private backups', 'score_threshold': 0}
    for owner, expected in (('alice', True), ('bob', False)):
        with call('/documents/query', query | {'document_ids': [documents[owner]['id']]}, 'POST', **member) as response:
            assert bool(json.load(response)['chunks']) is expected, 'Retrieval crossed a workspace boundary'
    refused(404, f"/documents/{documents['bob']['id']}/chunks", **member)
    refused(404, f"/documents/{documents['bob']['id']}", method='DELETE', **member)
    call(f"/documents/{documents['alice']['id']}", method='DELETE', **member).close()
    assert usage()[3:] == (0, False), 'Deleting a document must free its space'
    guard = 'from app.core.config import settings as s; assert not s.PAID_AI_ENABLED and s.MONTHLY_AI_BUDGET_USD == 0'
    subprocess.run(COMPOSE + ['exec', '-T', 'backend', 'python', '-c', guard], env=environment, check=True)
    assert saved_answer() is None, 'A saved answer still quotes a deleted document'
    call('/auth/sign-out', method='POST', cookie=cookie).close()
    refused(401, '/auth/me', cookie=cookie)

    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        stream.write(f"{PEOPLE['bob']}\t{links[PEOPLE['bob']]}\n")
    print('Accounts migration and deployment checks passed')


if __name__ == '__main__':
    main()
