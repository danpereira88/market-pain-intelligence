"""OpenAI provider (official SDK). Set model names and per-token prices in the project config."""
from __future__ import annotations

import os
from typing import Optional

from ..config import ModelChoice
from .base import LLMError, LLMProvider, LLMRefusal, LLMResponse


class OpenAIProvider(LLMProvider):
    name = "openai"
    paid = True

    def __init__(self, api_key: Optional[str] = None):
        try:
            import openai
        except ImportError as e:  # pragma: no cover
            raise LLMError("pip install openai to use the OpenAI provider") from e
        self._openai = openai
        self.client = openai.OpenAI(api_key=api_key or os.environ.get("OPENAI_API_KEY"))

    def complete(self, *, system, user, choice: ModelChoice, schema, task, context=None) -> LLMResponse:
        kwargs = dict(
            model=choice.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_completion_tokens=choice.max_tokens,
        )
        if schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": task.replace(".", "_")[:60], "schema": schema, "strict": True},
            }
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except self._openai.OpenAIError as e:
            raise LLMError(f"OpenAI error: {e}") from e
        msg = resp.choices[0].message
        if getattr(msg, "refusal", None):
            raise LLMRefusal(f"{task}: model refused")
        u = resp.usage
        return LLMResponse(text=msg.content or "", input_tokens=u.prompt_tokens if u else 0,
                           output_tokens=u.completion_tokens if u else 0, model=resp.model, usage_exact=bool(u))
