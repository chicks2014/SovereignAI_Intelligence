from typing import TypeVar

import httpx
import instructor
import openai
from pydantic import BaseModel

from ..models import LLMUnavailableError, SchemaValidationError

T = TypeVar("T", bound=BaseModel)

_COMPLETION_KWARGS = dict(temperature=0, max_tokens=1024)


class LLMClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000/v1",
        model: str = "llama-3-70b-instruct",
    ) -> None:
        self.model = model
        self._client = instructor.from_openai(
            openai.OpenAI(base_url=base_url, api_key="local")
        )
        self._async_client = instructor.from_openai(
            openai.AsyncOpenAI(base_url=base_url, api_key="local")
        )

    def complete(self, prompt: str, response_model: type[T]) -> T:
        try:
            return self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                response_model=response_model,
                max_retries=3,
                **_COMPLETION_KWARGS,
            )
        except (httpx.ConnectError, openai.APIConnectionError) as exc:
            raise LLMUnavailableError("LLM server is unreachable") from exc
        except (instructor.exceptions.InstructorRetryException, openai.BadRequestError) as exc:
            raise SchemaValidationError("LLM output failed schema validation") from exc

    async def acomplete(self, prompt: str, response_model: type[T]) -> T:
        try:
            return await self._async_client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                response_model=response_model,
                max_retries=3,
                **_COMPLETION_KWARGS,
            )
        except (httpx.ConnectError, openai.APIConnectionError) as exc:
            raise LLMUnavailableError("LLM server is unreachable") from exc
        except (instructor.exceptions.InstructorRetryException, openai.BadRequestError) as exc:
            raise SchemaValidationError("LLM output failed schema validation") from exc
