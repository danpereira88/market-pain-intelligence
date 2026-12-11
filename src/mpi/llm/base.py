"""LLM provider abstraction with caching, budget guarding and schema validation."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Type

from pydantic import BaseModel, ValidationError

from ..budget import BudgetManager
from ..config import ModelChoice
from ..db import Store


class LLMError(Exception):
    pass


class LLMRefusal(LLMError):
    pass


@dataclass
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    usage_exact: bool = True
    raw: dict = field(default_factory=dict)


class LLMProvider:
    name: str = "base"
    paid: bool = True

    def complete(self, *, system: str, user: str, choice: ModelChoice, schema: Optional[dict],
                 task: str, context: Optional[dict] = None) -> LLMResponse:  # pragma: no cover - interface
        raise NotImplementedError


def to_strict_schema(model: Type[BaseModel]) -> dict:
    """Convert a Pydantic model's JSON schema to the strict subset accepted by structured-output APIs:
    refs inlined, additionalProperties false, every property required, unsupported keywords removed."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return resolve(copy.deepcopy(defs[name]))
            out = {}
            for k, v in node.items():
                if k in ("title", "default", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
                         "minLength", "maxLength", "minItems", "maxItems", "pattern", "format"):
                    continue
                out[k] = resolve(v)
            if out.get("type") == "object" and "properties" in out:
                out["additionalProperties"] = False
                out["required"] = list(out["properties"].keys())
            return out
        if isinstance(node, list):
            return [resolve(x) for x in node]
        return node

    return resolve(schema)


def _extract_json(text: str) -> Any:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start >= 0:
        return json.loads(text[start: max(text.rfind("}"), text.rfind("]")) + 1])
    raise LLMError("model did not return JSON")


class LLMClient:
    """Routes calls to providers; applies cache -> budget guard -> call -> validate -> record usage."""

    def __init__(self, store: Store, budget: BudgetManager, providers: dict[str, LLMProvider]):
        self.store = store
        self.budget = budget
        self.providers = providers

    def structured(self, *, task: str, choice: ModelChoice, system: str, user: str, schema: Type[BaseModel],
                   context: Optional[dict] = None) -> BaseModel:
        provider = self.providers.get(choice.provider)
        if provider is None:
            raise LLMError(f"LLM provider '{choice.provider}' is not configured")
        strict = to_strict_schema(schema)
        key = hashlib.sha256(json.dumps(
            [choice.provider, choice.model, choice.effort, system, user, strict, task], sort_keys=True
        ).encode()).hexdigest()
        cached = self.store.cache_get("llm", key)
        if cached is not None:
            self.budget.record(choice.provider, "llm", 0.0, model=choice.model, cached=True)
            return schema.model_validate_json(cached)

        last_err: Optional[Exception] = None
        for attempt in range(2):
            if provider.paid:
                self.budget.guard_llm(choice.provider, choice.model, len(system) + len(user), choice.max_tokens)
            resp = provider.complete(system=system, user=user, choice=choice, schema=strict, task=task,
                                     context=context)
            if provider.paid:
                cost, uncertain = self.budget.llm_cost(choice.model, resp.input_tokens, resp.output_tokens)
                self.budget.record(choice.provider, "llm", cost, model=choice.model, input_tokens=resp.input_tokens,
                                   output_tokens=resp.output_tokens, estimated=uncertain or not resp.usage_exact)
            else:
                self.budget.record(choice.provider, "llm", 0.0, model=choice.model,
                                   input_tokens=resp.input_tokens, output_tokens=resp.output_tokens)
            try:
                data = _extract_json(resp.text)
                obj = schema.model_validate(data)
            except (LLMError, ValidationError, json.JSONDecodeError) as e:
                last_err = e
                user = user + "\n\nYour previous answer was not valid JSON for the schema. Return only valid JSON."
                continue
            self.store.cache_put("llm", key, obj.model_dump_json())
            return obj
        raise LLMError(f"{task}: invalid structured output after retry: {last_err}")
