"""Guided offline demo: synthetic PDFs, disposable accounts and storage of its own. Needs Docker and Python 3.9+.

  start   set the demo up the first time; afterwards only start it again, keeping what is in it
  stop    stop it and keep its data
  reset   delete this demo's own data and set it up again
  remove  delete this demo's own data
"""
import argparse
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / '.demo'
ACCOUNTS, PDFS = FOLDER / 'accounts.json', FOLDER / 'pdfs'
PROJECT, LABEL = 'document-chat-demo', 'document-chat.disposable-demo'
APP, API = 'http://localhost:3002', 'http://localhost:8008/api/v1'
COMPOSE = ['docker', 'compose', '--env-file', os.devnull, '--project-directory', str(ROOT), '-p', PROJECT,
           '-f', str(ROOT / 'docker-compose.yml'), '-f', str(ROOT / 'docker-compose.demo.yml')]
LYRA, LYRA_READER, ORION = 'maya@lyra.example.test', 'ravi@lyra.example.test', 'omar@orion.example.test'
CREATE = f'''set -e; umask 077
python -m operations.accounts create-admin --vectors /app/data/chroma_db/demo --email {LYRA} --email {ORION} \
  --links-output /tmp/links.tsv --app-url {APP} >&2
cat /tmp/links.tsv'''

SYNTHETIC = 'Synthetic document for a software demonstration. It describes no real organization.'
LYRA_FILES = {
    'lyra-backup-policy.pdf': [
        ['Lyra Backup Policy', SYNTHETIC, '', '1. Scope',
         'This policy covers the Lyra production database and customer file storage.',
         'The platform team owns every backup job and reviews failures each morning.'],
        ['2. Retention', 'Lyra production backups are retained for 30 days.',
         'Lyra staging backups are retained for 7 days.', '', '3. Restore tests',
         'The platform team restores one production backup every quarter and records the result.'],
    ],
    'lyra-incident-response.pdf': [
        ['Lyra Incident Response', SYNTHETIC, '', '1. Severity levels',
         'A severity 1 incident means that customers cannot sign in or read their documents.',
         'The on-call engineer acknowledges a severity 1 incident within 15 minutes.'],
        ['2. Communication', 'The incident lead updates the status page every 30 minutes until service returns.', '',
         '3. Review', 'A written review is due within 5 working days of the incident.'],
    ],
}
ORION_FILES = {
    'orion-backup-policy.pdf': [
        ['Orion Backup Policy', SYNTHETIC, '', '1. Retention', 'Orion production backups are retained for 14 days.',
         'The Orion operations desk checks the backup report every Monday.'],
    ],
    **{f'orion-site-checklist-{site:02}.pdf': [
        [f'Orion Site Checklist {site:02}', SYNTHETIC, '', f'Site {site:02} is inspected on day {site} of each month.',
         'The inspector checks power, cooling and door access.']] for site in range(1, 10)},
}
# For the person giving the demo to upload by hand.
UPLOADS = {
    'lyra-remote-work.pdf': [
        ['Lyra Remote Work Policy', SYNTHETIC, '', '1. Equipment',
         'Lyra reimburses home office equipment up to 400 euros per year.', '', '2. Hours',
         'Remote staff are available between 10:00 and 15:00 in their local time zone.'],
    ],
    'orion-site-checklist-10.pdf': [
        ['Orion Site Checklist 10', SYNTHETIC, '', 'Site 10 is inspected on day 10 of each month.',
         'The inspector checks power, cooling and door access.'],
    ],
}


def make_pdf(pages):
    """A small text PDF built from the standard library alone, so the demo installs nothing."""
    count = len(pages)
    objects = ['<< /Type /Catalog /Pages 2 0 R >>',
               f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * page} 0 R' for page in range(count))}] /Count {count} >>",
               '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    for page, lines in enumerate(pages):
        text = ' '.join('({}) Tj T*'.format(re.sub(r'([\\()])', r'\\\1', line)) for line in lines)
        stream = f'BT /F1 11 Tf 18 TL 60 730 Td {text} ET'
        objects += [f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * page} 0 R >>',
                    f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream']
    body, offsets = '%PDF-1.4\n', []
    for number, item in enumerate(objects, 1):
        offsets.append(len(body))
        body += f'{number} 0 obj\n{item}\nendobj\n'
    table = ''.join(f'{offset:010} 00000 n \n' for offset in offsets)
    return (f'{body}xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}'
            f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n').encode('ascii')


def compose_environment(environment=os.environ):
    """Drop every variable the Compose file reads, so a real key or mode in this shell never reaches the demo."""
    read = set(re.findall(r'\$\{(\w+)', (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')))
    return {name: value for name, value in environment.items() if name not in read and not name.startswith('COMPOSE_')}


def compose(*arguments, capture=False):
    return subprocess.run([*COMPOSE, *arguments], env=compose_environment(), check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def demo_volumes():
    """This demo's volumes. Refuses to continue if one with the same name was not made by this script."""
    listed = subprocess.run(['docker', 'volume', 'ls', '-q'], check=True, text=True, stdout=subprocess.PIPE).stdout.split()
    names = [name for name in listed if name.startswith(PROJECT + '_')]
    for name in names:
        label = subprocess.run(['docker', 'volume', 'inspect', '-f', f'{{{{index .Labels "{LABEL}"}}}}', name],
                               check=True, text=True, stdout=subprocess.PIPE).stdout.strip()
        if label != 'true':
            sys.exit(f'The Docker volume {name} was not created by this demo, so nothing was changed. Rename or back it up first.')
    return names


def saved_accounts():
    return json.loads(ACCOUNTS.read_text(encoding='utf-8')) if ACCOUNTS.exists() else None


def save_accounts(value):
    FOLDER.mkdir(mode=0o700, exist_ok=True)
    temporary = FOLDER / 'accounts.tmp'
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2)
    os.replace(temporary, ACCOUNTS)


def require_free_ports():
    if compose('ps', '-q', capture=True).strip():
        return
    for port in (3002, 8008):
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                sys.exit(f'Port {port} is already in use. Stop the program that uses it, then try again. Nothing was changed.')


class Person:
    """One signed-in demo account, using the same API as the browser."""
    def __init__(self, email, password):
        self.cookie, self.workspace = '', ''
        with self.send('/auth/sign-in', {'email': email, 'password': password}) as response:
            cookies = SimpleCookie(response.headers['Set-Cookie'])
        self.cookie = '; '.join(f'{name}={morsel.value}' for name, morsel in cookies.items())
        with self.send('/auth/me') as response:
            self.workspace = json.load(response)['workspaces'][0]['id']

    def send(self, path, data=None, method=None, upload=None):
        headers = {'Content-Type': 'application/json', 'Origin': APP, 'X-Requested-With': 'document-chat'}
        headers |= {'Cookie': self.cookie} if self.cookie else {}
        headers |= {'X-Workspace-ID': self.workspace} if self.workspace else {}
        body = None if data is None else json.dumps(data).encode()
        if upload:
            boundary = uuid.uuid4().hex
            headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{upload.name}"\r\n'
                    'Content-Type: application/pdf\r\n\r\n').encode() + upload.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
        return urllib.request.urlopen(urllib.request.Request(API + path, data=body, headers=headers, method=method), timeout=60)


def public(path, data):
    Person.send(argparse.Namespace(cookie='', workspace=''), path, data).close()


def set_up():
    passwords = {email: '-'.join(['demo', *(secrets.token_hex(2) for _ in range(4))]) for email in (LYRA, LYRA_READER, ORION)}
    record = {
        'notice': 'Disposable accounts for the local demo. They work nowhere else and hold no real data.',
        'complete': False,
        'accounts': [
            {'email': LYRA, 'password': passwords[LYRA], 'workspace': 'Lyra Operations', 'role': 'admin'},
            {'email': LYRA_READER, 'password': passwords[LYRA_READER], 'workspace': 'Lyra Operations', 'role': 'reader'},
            {'email': ORION, 'password': passwords[ORION], 'workspace': 'Orion Operations', 'role': 'admin'},
        ],
    }
    save_accounts(record)
    for folder, files in (('lyra', LYRA_FILES), ('orion', ORION_FILES), ('upload-yourself', UPLOADS)):
        (PDFS / folder).mkdir(parents=True, exist_ok=True)
        for name, pages in files.items():
            (PDFS / folder / name).write_bytes(make_pdf(pages))

    compose('build')
    links = dict(line.split('\t') for line in compose('run', '--rm', '--no-deps', '-T', 'backend', 'sh', '-c', CREATE, capture=True).splitlines())
    compose('up', '-d', '--wait', '--wait-timeout', '180')
    people = {}
    for email, link in links.items():
        public('/auth/activate', {'token': link.split('#token=')[1], 'password': passwords[email]})
        people[email] = Person(email, passwords[email])
    for email, workspace, folder, files in ((LYRA, 'Lyra Operations', 'lyra', LYRA_FILES), (ORION, 'Orion Operations', 'orion', ORION_FILES)):
        with people[email].send('/session') as response:
            if json.load(response)['mode'] != 'demo':
                raise RuntimeError('The server is not in demo mode')
        people[email].send('/workspace', {'name': workspace}, 'PATCH').close()
        for name in files:
            people[email].send('/documents/upload', upload=PDFS / folder / name).close()
            print(f'Added {name} to {workspace}')
    with people[LYRA].send('/workspace/invitations', {'email': LYRA_READER, 'role': 'reader'}) as response:
        invitation = json.load(response)['token']
    public('/auth/accept-invitation', {'token': invitation, 'display_name': 'Ravi (demo reader)', 'password': passwords[LYRA_READER]})
    for person in people.values():
        person.send('/auth/sign-out', method='POST').close()
    save_accounts(record | {'complete': True})


def start():
    volumes, record = demo_volumes(), saved_accounts()
    if bool(volumes) != bool(record) or (record and not record['complete']):
        sys.exit('An earlier setup of this demo did not finish, or part of it was deleted. Run: python3 scripts/demo.py reset')
    require_free_ports()
    if record:
        compose('up', '-d', '--build', '--wait', '--wait-timeout', '180')
    else:
        set_up()
    print(f'\nThe demo is ready at {APP}\n')
    for account in saved_accounts()['accounts']:
        print(f"  {account['email']:<26} {account['role']:<7} {account['workspace']}")
    print(f'\nPasswords (disposable, this demo only): {ACCOUNTS.relative_to(ROOT)}'
          f'\nPDFs to upload yourself:                {(PDFS / "upload-yourself").relative_to(ROOT)}'
          '\nWalkthrough:                            docs/demo-walkthrough.md')


def remove():
    demo_volumes()
    compose('down', '--volumes', '--remove-orphans')
    if ACCOUNTS.exists():
        ACCOUNTS.unlink()
    if PDFS.is_dir():
        shutil.rmtree(PDFS)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['start', 'stop', 'reset', 'remove'])
    command = parser.parse_args(arguments).command
    if not shutil.which('docker'):
        sys.exit('Docker is required. Install and start Docker, then try again.')
    try:
        if command == 'stop':
            demo_volumes()
            compose('stop')
        if command in ('reset', 'remove'):
            if command == 'reset':
                require_free_ports()
            remove()
        if command in ('start', 'reset'):
            start()
    except urllib.error.HTTPError as error:
        sys.exit(f'Setup stopped: the demo server answered {error.code}: {error.read(500).decode(errors="replace")}')
    except (subprocess.CalledProcessError, urllib.error.URLError, RuntimeError) as error:
        sys.exit(f'{command} stopped: {error}. Check that Docker is running, then run it again.')


if __name__ == '__main__':
    main()
