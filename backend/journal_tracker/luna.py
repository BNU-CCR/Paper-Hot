"""OpenAI Responses requests and explicit provider selection for paper analysis."""

import time
from typing import List, Literal, Optional, Type

import anthropic
import requests
from pydantic import BaseModel, ConfigDict, ValidationError

from .config import Config


MODEL = "gpt-6-luna"
ENDPOINT = "https://api.openai.com/v1/responses"


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Method(Result):
    method: Literal["质性分析", "量化分析", "理论分析", "综述", "计算传播学", ""]


class Screening(Method):
    relevance: Literal["High", "Medium", "Low"]
    reason: str
    tags: List[str]
    summary: str


class MonthlyTopic(Result):
    title: str
    description: str
    paper_ids: List[int]


class MonthlyTopics(Result):
    topics: List[MonthlyTopic]


class TopicLabel(Result):
    topic_index: int
    label_zh: str
    description: str
    why_hot: str
    keywords: List[str]


class TopicLabels(Result):
    topics: List[TopicLabel]


class OpenAIServiceError(RuntimeError):
    """Stop the batch on provider errors without logging response bodies."""

    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f"OpenAI HTTP {status_code}" if status_code else "OpenAI connection failed")


class Luna:
    model = MODEL

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required")
        self._session = requests.Session()
        self._session.headers.update({"Authorization": f"Bearer {api_key}"})

    def complete(
        self, instructions: str, prompt: str, max_tokens: int,
        schema: Optional[Type[Result]] = None,
    ) -> str:
        text = {"verbosity": "low"}
        if schema:
            text["format"] = {
                "type": "json_schema", "name": schema.__name__,
                "schema": schema.model_json_schema(), "strict": True,
            }
        payload = {
            "model": self.model, "instructions": instructions, "input": prompt,
            "store": False, "service_tier": "default", "max_output_tokens": max_tokens,
            "reasoning": {"effort": "low" if schema else "none"}, "text": text,
        }
        data = self._post(payload)
        if data.get("status") != "completed" or data.get("error"):
            raise ValueError("OpenAI response did not complete")
        parts = []
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                raise ValueError("Invalid OpenAI message")
            if item.get("type") != "message" or item.get("role") != "assistant":
                continue
            if item.get("phase") not in (None, "final_answer"):
                continue
            if item.get("status", "completed") != "completed":
                raise ValueError("OpenAI message did not complete")
            for part in item.get("content") or []:
                if not isinstance(part, dict):
                    raise ValueError("Invalid OpenAI content")
                if part.get("type") == "refusal":
                    raise ValueError("OpenAI declined the request")
                if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                    parts.append(part["text"])
        content = "".join(parts).strip()
        if not content:
            raise ValueError("No final text returned by OpenAI")
        if schema:
            try:
                schema.model_validate_json(content)
            except ValidationError:
                raise ValueError(f"Invalid OpenAI {schema.__name__} result") from None
        return content

    def _post(self, payload: dict) -> dict:
        for attempt in range(3):
            delay = 2 ** attempt
            try:
                response = self._session.post(ENDPOINT, json=payload, timeout=120, allow_redirects=False)
            except requests.RequestException:
                if attempt == 2:
                    raise OpenAIServiceError(0) from None
            else:
                status = response.status_code
                if status == 200:
                    try:
                        data = response.json()
                    except ValueError:
                        raise ValueError("OpenAI returned invalid JSON") from None
                    if not isinstance(data, dict):
                        raise ValueError("OpenAI returned an invalid response")
                    return data
                if attempt == 2 or (status not in (408, 409, 429) and status < 500):
                    raise OpenAIServiceError(status)
                if status == 429:
                    try:
                        if response.json().get("error", {}).get("code") == "insufficient_quota":
                            raise OpenAIServiceError(status)
                    except (AttributeError, ValueError):
                        pass
                try:
                    delay = min(120, max(delay, float(response.headers.get("Retry-After", ""))))
                except ValueError:
                    pass
            time.sleep(delay)
        raise RuntimeError("OpenAI retry limit exceeded")


def analysis_client(config: Config, api_key: Optional[str] = None):
    """Select exactly one provider. A failed request never changes the destination."""
    if config.ai_provider == "openai":
        return Luna(api_key or config.openai_api_key), MODEL
    key = api_key or config.anthropic_api_key
    if not key:
        raise ValueError("ANTHROPIC_API_KEY is required")
    kwargs = {"api_key": key}
    if config.anthropic_base_url:
        kwargs["base_url"] = config.anthropic_base_url
    return anthropic.Anthropic(**kwargs), config.claude_model
