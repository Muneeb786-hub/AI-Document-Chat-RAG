"""Explicit outbound-data consent and best-effort masking at every provider adapter."""
from app.core.config import settings
from app.core.exceptions import LLMServiceException
from app.core.security import redact_sensitive_pii

POLICY_VERSION = 'redacted-transfer-v1'


def prepare_provider_text(text):
    if not settings.ALLOW_EXTERNAL_AI:
        raise LLMServiceException('External AI transfers are disabled. Use demo mode or explicitly approve the outbound data policy.')
    return redact_sensitive_pii(text)
