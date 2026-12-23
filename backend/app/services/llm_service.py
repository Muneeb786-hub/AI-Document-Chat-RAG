from typing import AsyncGenerator, Dict, List, Optional
from openai import AsyncOpenAI
from app.core.config import settings
from app.core.data_policy import prepare_provider_text
from app.core.spending import MODELS, PaidCallsUnavailable, paid_call, report
from app.core.logging import logger
from app.core.exceptions import LLMServiceException
from app.interfaces.llm import BaseLLMService

MAX_ANSWER_TOKENS = 2048


class OpenAILLMService(BaseLLMService):
    """Live generation only. Demo excerpt rendering belongs to the RAG service."""

    def __init__(self):
        self._model = settings.OPENAI_MODEL
        self._temperature = settings.OPENAI_TEMPERATURE
        key = settings.OPENAI_API_KEY.strip()
        self._client = AsyncOpenAI(api_key=key, timeout=60.0, max_retries=0) if settings.APP_MODE == "live" and key and key != "your_openai_api_key_here" else None

    async def stream_response(self, messages: List[Dict[str, str]], temperature: Optional[float] = None) -> AsyncGenerator[str, None]:
        if settings.APP_MODE != "live" or self._client is None:
            raise LLMServiceException("Live AI generation is not configured.")
        messages = [{**message, "content":prepare_provider_text(message["content"])} for message in messages]
        # Empty-message calls must still enforce the transfer policy.
        prepare_provider_text("")
        stream = None
        try:
            stream, call_id = await paid_call(self._model, [message["content"] for message in messages], lambda: self._client.chat.completions.create(
                model=self._model, messages=messages,
                temperature=self._temperature if temperature is None else temperature,
                max_completion_tokens=MAX_ANSWER_TOKENS, stream=True, stream_options={"include_usage": True},
                **dict(MODELS[self._model].options),
            ), MAX_ANSWER_TOKENS)
            emitted = False
            completed = False
            async for chunk in stream:
                if getattr(chunk, "usage", None):
                    await report(call_id, self._model, chunk.usage)
                if chunk.choices and chunk.choices[0].delta.content:
                    emitted = True
                    yield chunk.choices[0].delta.content
                if chunk.choices and getattr(chunk.choices[0], "finish_reason", None) == "stop":
                    completed = True
                if chunk.choices and getattr(chunk.choices[0], "finish_reason", None) in {"length", "content_filter"}:
                    raise LLMServiceException("The AI response could not be completed.")
            if not completed:
                raise LLMServiceException("The AI response ended before completion was confirmed.")
            if not emitted:
                raise LLMServiceException("The AI provider returned no answer.")
        except PaidCallsUnavailable:
            raise
        except Exception as exc:
            logger.error("AI generation failed (%s).", type(exc).__name__)
            raise LLMServiceException("AI generation failed. Please retry; no replacement answer was generated.") from exc
        finally:
            if stream is not None:
                await stream.close()

    async def generate_response(self, messages: List[Dict[str, str]], temperature: Optional[float] = None) -> str:
        return "".join([token async for token in self.stream_response(messages, temperature)]).strip()


llm_service = OpenAILLMService()
