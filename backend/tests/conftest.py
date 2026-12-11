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
    "USER_CREDENTIALS":"", "LEGACY_OWNER_ID":"", "APP_MODE": "demo", "WORKSPACE_ACCESS_TOKEN": TEST_TOKEN, "OPENAI_API_KEY": "",
    "CHROMA_PERSIST_DIRECTORY": str(Path(_test_storage.name) / "vectors"),
    "UPLOAD_DIRECTORY": str(Path(_test_storage.name) / "uploads"),
    "SIMILARITY_SCORE_THRESHOLD": "0", "ANONYMIZED_TELEMETRY": "False",
})

import pytest

@pytest.fixture(autouse=True)
def reset_rate_limits():
    from app.core.rate_limiter import upload_rate_limiter, chat_rate_limiter
    upload_rate_limiter._access_records.clear()
    chat_rate_limiter._access_records.clear()
    yield
