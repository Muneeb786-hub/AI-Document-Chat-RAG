"""The guided demo must stay offline and must never touch storage it did not create. No Docker daemon needed."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
HAS_DOCKER = shutil.which('docker') is not None
HOSTILE = {'APP_MODE': 'live', 'OPENAI_API_KEY': 'sk-must-not-be-used', 'ALLOW_EXTERNAL_AI': 'true', 'PAID_AI_ENABLED': 'true',
           'MONTHLY_AI_BUDGET_USD': '900', 'ACCESS_MODE': 'token', 'WORKSPACE_ACCESS_TOKEN': 'real-token', 'USER_CREDENTIALS': '{"a":{}}',
           'SIMULATED_BILLING': 'false', 'FOLLOW_UP_QUESTIONS': 'true', 'BACKEND_CORS_ORIGINS': '["https://example.test"]'}


@pytest.fixture
def demo(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('guided_demo', ROOT / 'scripts' / 'demo.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'FOLDER', tmp_path / '.demo')
    monkeypatch.setattr(module, 'ACCOUNTS', tmp_path / '.demo' / 'accounts.json')
    monkeypatch.setattr(module, 'PDFS', tmp_path / '.demo' / 'pdfs')
    monkeypatch.setattr(module.shutil, 'which', lambda _: '/usr/bin/docker')
    return module


def fake_docker(demo, monkeypatch, volumes, label='true'):
    """Records every Docker command instead of running it."""
    calls = []

    def run(command, **_):
        calls.append(command)
        output = ''
        if command[:3] == ['docker', 'volume', 'ls']:
            output = '\n'.join(volumes)
        elif command[:3] == ['docker', 'volume', 'inspect']:
            output = label
        elif 'ps' in command:
            output = 'running'
        return SimpleNamespace(stdout=output)
    monkeypatch.setattr(demo.subprocess, 'run', run)
    return calls


def changes(calls):
    return [call for call in calls if {'up', 'down', 'build', 'run', 'stop'} & set(call)]


@pytest.mark.parametrize('command', ['start', 'stop', 'reset', 'remove'])
def test_storage_made_by_something_else_is_never_changed(demo, monkeypatch, command):
    calls = fake_docker(demo, monkeypatch, ['document-chat-demo_chroma_data'], label='')
    with pytest.raises(SystemExit, match='was not created by this demo'):
        demo.main([command])
    assert changes(calls) == []


def test_every_command_stays_inside_the_demo_project(demo, monkeypatch):
    calls = fake_docker(demo, monkeypatch, ['aidocumentchatrag_chroma_data', 'document-chat-demo_chroma_data'])
    demo.save_accounts({'complete': True, 'accounts': []})
    demo.PDFS.mkdir()
    kept = demo.FOLDER / 'my-notes.txt'
    kept.write_text('kept')
    demo.main(['remove'])
    assert not any('aidocumentchatrag' in part for call in calls for part in call)
    down, = changes(calls)
    assert down[down.index('-p') + 1] == 'document-chat-demo' and '--volumes' in down
    assert kept.exists() and not demo.ACCOUNTS.exists() and not demo.PDFS.exists()


def test_starting_again_keeps_the_data_and_the_passwords(demo, monkeypatch, capsys):
    calls = fake_docker(demo, monkeypatch, ['document-chat-demo_chroma_data'])
    record = {'complete': True, 'accounts': [{'email': 'a@example.test', 'password': 'disposable secret', 'workspace': 'A', 'role': 'admin'}]}
    demo.save_accounts(record)
    monkeypatch.setattr(demo, 'compose_environment', dict)
    monkeypatch.setattr(demo, 'ROOT', demo.FOLDER.parent)
    monkeypatch.setattr(demo, 'set_up', lambda: pytest.fail('A finished demo must not be set up again'))
    demo.main(['start'])
    assert [call for call in changes(calls) if 'down' in call or 'run' in call] == []
    assert demo.saved_accounts() == record
    assert demo.ACCOUNTS.stat().st_mode & 0o077 == 0
    assert 'disposable secret' not in capsys.readouterr().out


@pytest.mark.parametrize('volumes, record', [
    (['document-chat-demo_chroma_data'], None), ([], {'complete': True}), (['document-chat-demo_chroma_data'], {'complete': False}),
])
def test_an_unfinished_setup_asks_for_a_reset_instead_of_guessing(demo, monkeypatch, volumes, record):
    calls = fake_docker(demo, monkeypatch, volumes)
    if record:
        demo.save_accounts(record)
    with pytest.raises(SystemExit, match='demo.py reset'):
        demo.main(['start'])
    assert changes(calls) == []


class _BusySocket:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def settimeout(self, _):
        pass

    def connect_ex(self, _):
        return 0


def test_ports_used_by_another_program_stop_the_setup(demo, monkeypatch):
    calls = fake_docker(demo, monkeypatch, [])
    monkeypatch.setattr(demo, 'compose', lambda *_, **__: '')
    monkeypatch.setattr(demo.socket, 'socket', _BusySocket)
    with pytest.raises(SystemExit, match='already in use'):
        demo.main(['start'])
    assert changes(calls) == [] and not demo.ACCOUNTS.exists()


def test_the_generated_pdfs_are_readable_and_fill_the_free_plan_exactly(demo):
    from app.core.plans import FREE
    import fitz
    for name, pages in (demo.LYRA_FILES | demo.ORION_FILES | demo.UPLOADS).items():
        with fitz.open(stream=demo.make_pdf(pages), filetype='pdf') as pdf:
            assert not pdf.is_repaired, name
            for page, lines in zip(pdf, pages, strict=True):
                text = page.get_text()
                assert all(line in text for line in lines), name
    assert len(demo.ORION_FILES) == FREE.documents


@pytest.mark.parametrize('cleaned', [True, False])
def test_a_real_key_or_mode_in_the_shell_never_reaches_the_demo(demo, cleaned):
    if not HAS_DOCKER:
        pytest.skip('Docker CLI unavailable')
    environment = os.environ | HOSTILE
    # The Compose file alone must be enough, even when someone runs it without the script.
    environment = demo.compose_environment(environment) if cleaned else environment
    result = subprocess.run([*demo.COMPOSE, 'config', '--format', 'json'], env=environment, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    values = config['services']['backend']['environment']
    assert {name: values[name] for name in HOSTILE} == {
        'APP_MODE': 'demo', 'OPENAI_API_KEY': '', 'ALLOW_EXTERNAL_AI': 'false', 'PAID_AI_ENABLED': 'false', 'MONTHLY_AI_BUDGET_USD': '0',
        'ACCESS_MODE': 'accounts', 'WORKSPACE_ACCESS_TOKEN': '', 'USER_CREDENTIALS': '', 'SIMULATED_BILLING': 'true',
        'FOLLOW_UP_QUESTIONS': 'false', 'BACKEND_CORS_ORIGINS': '["http://localhost:3002"]'}
    assert all(volume['labels'][demo.LABEL] == 'true' and volume['name'].startswith('document-chat-demo_') for volume in config['volumes'].values())
    assert all(port['host_ip'] == '127.0.0.1' for service in config['services'].values() for port in service['ports'])
