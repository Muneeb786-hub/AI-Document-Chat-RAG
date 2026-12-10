"""Verify independently named Compose workspaces without requiring a Docker daemon."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import pytest


def test_compose_projects_do_not_claim_global_container_names():
    if not shutil.which('docker'):
        pytest.skip('Docker CLI unavailable')
    root = Path(__file__).resolve().parents[2]
    env = os.environ | {'APP_MODE':'demo', 'WORKSPACE_ACCESS_TOKEN':'configuration-test-token-' + 'x'*40}
    configs = []
    for name in ['verification-one', 'verification-two']:
        result = subprocess.run(['docker','compose','--env-file','/dev/null','-p',name,'config','--format','json'],
                                cwd=root, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, 'Compose configuration failed'
        config = json.loads(result.stdout)
        assert all('container_name' not in service for service in config['services'].values())
        configs.append(config)
    assert configs[0]['volumes']['chroma_data']['name'] != configs[1]['volumes']['chroma_data']['name']
