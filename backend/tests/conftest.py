"""Tests use isolated demo storage and never inherit real provider credentials."""
import atexit
import os
import tempfile
from pathlib import Path

_test_storage = tempfile.TemporaryDirectory(prefix="rag-tests-")
atexit.register(_test_storage.cleanup)
TEST_TOKEN = "test-workspace-token-" + "x" * 40
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}
os.environ.update({
    # Scripted providers only: there is no key, so nothing can be sent or billed.
    "PAID_AI_ENABLED": "true", "MONTHLY_AI_BUDGET_USD": "1000",
    "ALLOW_EXTERNAL_AI":"true", "USER_CREDENTIALS":"", "LEGACY_OWNER_ID":"", "APP_MODE": "demo", "WORKSPACE_ACCESS_TOKEN": TEST_TOKEN, "OPENAI_API_KEY": "",
    "CHROMA_PERSIST_DIRECTORY": str(Path(_test_storage.name) / "vectors"),
    "UPLOAD_DIRECTORY": str(Path(_test_storage.name) / "uploads"),
    "SIMILARITY_SCORE_THRESHOLD": "0", "ANONYMIZED_TELEMETRY": "False",
})

import pytest

@pytest.fixture(autouse=True)
def shared_workspace_scope():
    """Direct service calls act as the shared workspace; missing-scope tests clear this explicitly."""
    from app.core.identity import owner_scope
    with owner_scope('legacy'):
        yield


@pytest.fixture
def offline_scope(shared_workspace_scope):
    """Explicit all-corpus access, for tests that act as startup or an offline migration."""
    from app.core.identity import system_scope
    with system_scope():
        yield


@pytest.fixture(autouse=True)
def reset_rate_limits():
    from app.core.rate_limiter import upload_rate_limiter, chat_rate_limiter
    upload_rate_limiter.reset()
    chat_rate_limiter.reset()
    yield
