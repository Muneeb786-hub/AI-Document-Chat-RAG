import hashlib
import math
import re
from typing import List
from openai import AsyncOpenAI
from app.core.config import settings
from app.core.data_policy import prepare_provider_text
from app.core.spending import PaidCallsUnavailable, paid_call, report
from app.core.logging import logger
from app.core.exceptions import LLMServiceException
from app.interfaces.embedding import BaseEmbeddingService


class OpenAIEmbeddingService(BaseEmbeddingService):
    """Live OpenAI embeddings or explicitly selected demo lexical vectors; never fallback."""

    def __init__(self):
        self._model = settings.EMBEDDING_MODEL
        self._dimension = settings.EMBEDDING_DIMENSION
        key = settings.OPENAI_API_KEY.strip()
        self._client = AsyncOpenAI(api_key=key, timeout=60.0, max_retries=0) if settings.APP_MODE == "live" and key and key != "your_openai_api_key_here" else None

    @property
    def dimension(self) -> int:
        return self._dimension

    def _demo_vector(self, text: str) -> List[float]:
        # Feature hashing is lexical matching, not a semantic embedding model.
        vector = [0.0] * self._dimension
        for word in re.findall(r"\w+", text.casefold()):
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            vector[int.from_bytes(digest[:4], "big") % self._dimension] += 1.0
        magnitude = math.sqrt(sum(x*x for x in vector))
        if not magnitude:
            raise LLMServiceException("The text contains no searchable words.")
        return [x / magnitude for x in vector]

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        if settings.APP_MODE == "demo":
            return [self._demo_vector(text) for text in texts]
        if self._client is None:
            raise LLMServiceException("Live embeddings are not configured.")
        texts = [prepare_provider_text(text) for text in texts]
        try:
            vectors = []
            for start in range(0, len(texts), 64):
                batch = texts[start:start+64]
                response, call_id = await paid_call(self._model, batch, lambda: self._client.embeddings.create(
                    model=self._model, input=batch, dimensions=self._dimension))
                await report(call_id, self._model, getattr(response, "usage", None))
                data = sorted(response.data, key=lambda item: item.index)
                if (len(data) != len(batch) or [item.index for item in data] != list(range(len(batch)))
                        or any(len(item.embedding) != self._dimension
                               or any(not math.isfinite(value) for value in item.embedding)
                               or not any(value != 0 for value in item.embedding) for item in data)):
                    raise ValueError("Unexpected embedding response dimensions or count")
                vectors.extend(item.embedding for item in data)
            return vectors
        except PaidCallsUnavailable:
            raise
        except Exception as exc:
            logger.error("Embedding request failed (%s).", type(exc).__name__)
            raise LLMServiceException("Embedding generation failed. The operation was not completed.") from exc

    async def embed_query(self, query: str) -> List[float]:
        return (await self.embed_texts([query]))[0]


embedding_service = OpenAIEmbeddingService()
