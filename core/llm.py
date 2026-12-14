"""Thin OpenAI wrapper that returns parsed JSON using Structured Outputs.

Falls back to JSON mode if a model does not accept a strict json_schema, and
retries transient errors with exponential backoff.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    log: list = field(default_factory=list)

    def add(self, model: str, purpose: str, resp) -> None:
        self.calls += 1
        u = getattr(resp, "usage", None)
        if u:
            self.input_tokens += getattr(u, "prompt_tokens", 0) or 0
            self.output_tokens += getattr(u, "completion_tokens", 0) or 0
        self.log.append((model, purpose))


class LLM:
    """Callable used by the pipeline: llm(model, system, user, schema, name, purpose) -> dict."""

    def __init__(self, api_key: str, base_url: str | None = None, reasoning_effort: str | None = None,
                 timeout: float = 90.0):
        from openai import OpenAI

        kwargs = {"api_key": api_key, "timeout": timeout, "max_retries": 1}
        if base_url:
            kwargs["base_url"] = base_url
        self.client = OpenAI(**kwargs)
        self.reasoning_effort = reasoning_effort
        self.usage = Usage()
        self._no_schema: set[str] = set()
        self._no_effort: set[str] = set()

    def __call__(self, model: str, system: str, user: str, schema: dict, name: str,
                 purpose: str = "", effort: str | None = None) -> dict:
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                return self._once(model, system, user, schema, name, purpose, effort)
            except Exception as e:  # noqa: BLE001
                msg = str(e).lower()
                last_err = e
                if "reasoning_effort" in msg or "reasoning effort" in msg:
                    self._no_effort.add(model)
                    continue
                if "json_schema" in msg or "response_format" in msg:
                    self._no_schema.add(model)
                    continue
                if any(s in msg for s in ("invalid api key", "incorrect api key", "model_not_found",
                                          "does not exist", "insufficient_quota")):
                    raise
                time.sleep(1 + attempt)
        raise RuntimeError(f"OpenAI call failed after retries ({purpose}): {last_err}")

    def _once(self, model, system, user, schema, name, purpose, effort=None) -> dict:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        eff = effort or self.reasoning_effort
        if eff and model not in self._no_effort:
            kwargs["reasoning_effort"] = eff
        if model in self._no_schema:
            kwargs["response_format"] = {"type": "json_object"}
            kwargs["messages"][0]["content"] += (
                "\n\nReturn ONLY a JSON object matching this JSON Schema:\n" + json.dumps(schema))
        else:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": name, "schema": schema, "strict": True},
            }
        resp = self.client.chat.completions.create(**kwargs)
        self.usage.add(model, purpose, resp)
        choice = resp.choices[0]
        if getattr(choice.message, "refusal", None):
            raise RuntimeError(f"Model refused: {choice.message.refusal}")
        content = choice.message.content or "{}"
        return json.loads(content)


LLMCallable = Callable[..., dict]
