"""Unit tests for LLMClient error handling."""

from unittest.mock import MagicMock, patch

import httpx
import instructor.exceptions
import pytest
from pydantic import BaseModel

from src.llm.client import LLMClient
from src.models import LLMUnavailableError, SchemaValidationError


class _TestModel(BaseModel):
    value: str


@patch("src.llm.client.instructor.from_openai")
def test_complete_raises_llm_unavailable_on_connect_error(mock_from_openai):
    """Task 5.2: LLMUnavailableError is raised when the server is unreachable."""
    mock_instructor_client = MagicMock()
    mock_instructor_client.chat.completions.create.side_effect = httpx.ConnectError(
        "Connection refused"
    )
    mock_from_openai.return_value = mock_instructor_client

    client = LLMClient()

    with pytest.raises(LLMUnavailableError):
        client.complete("test prompt", _TestModel)


@patch("src.llm.client.instructor.from_openai")
def test_complete_raises_schema_validation_on_retry_exception(mock_from_openai):
    """Task 5.3: SchemaValidationError is raised after instructor exhausts retries."""
    mock_instructor_client = MagicMock()
    mock_instructor_client.chat.completions.create.side_effect = (
        instructor.exceptions.InstructorRetryException(
            message="Max retries exceeded",
            last_completion=None,
            n_attempts=3,
            total_usage=None,
            messages=[],
        )
    )
    mock_from_openai.return_value = mock_instructor_client

    client = LLMClient()

    with pytest.raises(SchemaValidationError):
        client.complete("test prompt", _TestModel)
