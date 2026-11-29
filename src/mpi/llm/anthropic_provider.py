"""Anthropic Claude provider (official SDK)."""
from __future__ import annotations

import os
from typing import Optional

from ..config import ModelChoice
from .base import LLMError, LLMProvider, LLMRefusal, LLMResponse

# Models that accept server-side refusal fallbacks ("default" routes by refusal category).
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-opus-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider(LLMProvider):
    name = "anthropic"
    paid = True

    def __init__(self, api_key: Optional[str] = None, use_fallbacks: bool = True):
        try:
            import anthropic  # noqa: F401
        except ImportError as e:  # pragma: no cover
            raise LLMError("pip install anthropic to use the Anthropic provider") from e
        import anthropic

        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.use_fallbacks = use_fallbacks
        self._anthropic = anthropic

    def complete(self, *, system, user, choice: ModelChoice, schema, task, context=None) -> LLMResponse:
        kwargs = dict(
            model=choice.model,
            max_tokens=choice.max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
        )
        output_config: dict = {}
        if choice.effort:
            output_config["effort"] = choice.effort
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        if output_config:
            kwargs["output_config"] = output_config
        a = self._anthropic
        try:
            if self.use_fallbacks and choice.model in _FALLBACK_MODELS:
                resp = self.client.beta.messages.create(betas=[_FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = self.client.messages.create(**kwargs)
        except a.BadRequestError as e:
            if schema is not None and "format" in str(e).lower():
                # Schema not accepted: retry without structured output; caller validates JSON itself.
                kwargs["output_config"].pop("format", None)
                if not kwargs["output_config"]:
                    kwargs.pop("output_config")
                kwargs["messages"][0]["content"] = user + "\n\nReturn only JSON matching this schema:\n" + str(schema)
                resp = self.client.messages.create(**kwargs)
            else:
                raise LLMError(f"Anthropic request rejected: {e}") from e
        except a.RateLimitError as e:
            raise LLMError(f"Anthropic rate limit: {e}") from e
        except a.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e}") from e
        except a.APIConnectionError as e:
            raise LLMError(f"Anthropic connection error: {e}") from e
        if resp.stop_reason == "refusal":
            raise LLMRefusal(f"{task}: model declined the request")
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        u = resp.usage
        in_tok = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) \
            + (getattr(u, "cache_read_input_tokens", 0) or 0)
        return LLMResponse(text=text, input_tokens=in_tok, output_tokens=u.output_tokens or 0, model=resp.model)
