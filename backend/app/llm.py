"""LLM gateway.

Responsibilities: one place for retries, timeouts, model fallback, cost/latency
accounting, fault injection and structured output. Agent code never calls an
HTTP API directly, which keeps the provider swappable (a ScriptedLLM with the
same interface is used by the test-suite).
"""
from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx

from .config import get_settings
from .db import session_scope
from .models import LLMCall

log = logging.getLogger("resolveai.llm")

# USD per 1M tokens (input, output). Thinking tokens are billed as output.
PRICING = {
    "gemini-3.5-flash": (0.30, 2.50),
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-pro": (1.25, 10.0),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-3-flash-preview": (0.50, 3.00),
    "gemini-3-pro-preview": (2.00, 12.0),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = PRICING.get(model, (0.30, 2.50))
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


class LLMError(Exception):
    pass


@dataclass
class LLMResponse:
    text: str = ""
    function_calls: list[dict] = field(default_factory=list)  # [{"name":..., "args": {...}}]
    parts: list[dict] = field(default_factory=list)            # raw model parts (to echo back)
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


class BaseLLM:
    def generate(self, contents: list[dict], *, system: str = "", tools: list[dict] | None = None,
                 model: str | None = None, purpose: str = "agent", case_id: int | None = None,
                 run_id: int | None = None, json_schema: dict | None = None,
                 temperature: float | None = None, thinking_budget: int | None = None) -> LLMResponse:
        raise NotImplementedError

    def generate_json(self, prompt: str, schema: dict, *, system: str = "", model: str | None = None,
                      purpose: str = "json", case_id: int | None = None) -> dict:
        resp = self.generate([{"role": "user", "parts": [{"text": prompt}]}], system=system,
                             model=model, purpose=purpose, case_id=case_id, json_schema=schema,
                             thinking_budget=0)
        try:
            return json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {resp.text[:200]}") from exc


def _record(**kw) -> None:
    try:
        with session_scope() as db:
            db.add(LLMCall(**kw))
    except Exception:  # observability must never break the request path
        log.exception("failed to record llm call")


def _fault_rate() -> float:
    try:
        from .services import get_setting
        with session_scope() as db:
            return float(get_setting(db, "fault_llm_error_rate") or 0.0)
    except Exception:
        return 0.0


class GeminiLLM(BaseLLM):
    BASE = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self):
        self.s = get_settings()
        self._client = httpx.Client(timeout=self.s.llm_timeout_seconds)

    def _call_once(self, model: str, body: dict) -> dict:
        if random.random() < _fault_rate():
            raise LLMError("Injected fault: simulated LLM provider outage (HTTP 503)")
        r = self._client.post(f"{self.BASE}/{model}:generateContent", json=body,
                              headers={"x-goog-api-key": self.s.gemini_api_key})
        if r.status_code in (429, 500, 502, 503, 504):
            raise LLMError(f"retryable HTTP {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:500]}")
        return r.json()

    def generate(self, contents, *, system="", tools=None, model=None, purpose="agent", case_id=None,
                 run_id=None, json_schema=None, temperature=None, thinking_budget=None) -> LLMResponse:
        if not self.s.gemini_api_key:
            raise LLMError("GEMINI_API_KEY is not configured")
        primary = model or self.s.llm_model
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": self.s.llm_temperature if temperature is None else temperature},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]
            body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
        if json_schema:
            body["generationConfig"]["responseMimeType"] = "application/json"
            body["generationConfig"]["responseSchema"] = json_schema
        if thinking_budget is not None and "2.5" in primary:
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": thinking_budget}

        models = [primary]
        if self.s.llm_fallback_model and self.s.llm_fallback_model != primary:
            models.append(self.s.llm_fallback_model)

        last_err: Exception | None = None
        attempt = 0
        for m in models:
            body_m = dict(body)
            if "thinkingConfig" in body["generationConfig"] and "2.5" not in m:
                body_m["generationConfig"] = {k: v for k, v in body["generationConfig"].items() if k != "thinkingConfig"}
            for i in range(self.s.llm_max_retries):
                attempt += 1
                t0 = time.perf_counter()
                try:
                    data = self._call_once(m, body_m)
                    latency = int((time.perf_counter() - t0) * 1000)
                    resp = self._parse(data, m, latency)
                    _record(case_id=case_id, run_id=run_id, purpose=purpose, model=m,
                            input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
                            latency_ms=latency, cost_usd=resp.cost_usd, ok=True, attempt=attempt)
                    return resp
                except (LLMError, httpx.HTTPError) as exc:
                    latency = int((time.perf_counter() - t0) * 1000)
                    last_err = exc
                    _record(case_id=case_id, run_id=run_id, purpose=purpose, model=m, latency_ms=latency,
                            ok=False, error=str(exc)[:500], attempt=attempt)
                    retryable = isinstance(exc, httpx.HTTPError) or "retryable" in str(exc) or "Injected" in str(exc)
                    if not retryable:
                        break
                    time.sleep(min(8.0, 0.8 * (2 ** i)) + random.random() * 0.3)
            log.warning("model %s failed, falling back: %s", m, last_err)
        raise LLMError(f"LLM unavailable after {attempt} attempts: {last_err}")

    @staticmethod
    def _parse(data: dict, model: str, latency: int) -> LLMResponse:
        usage = data.get("usageMetadata", {})
        inp = usage.get("promptTokenCount", 0)
        out = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
        cands = data.get("candidates") or []
        if not cands:
            fb = data.get("promptFeedback", {})
            raise LLMError(f"No candidates returned (blocked?): {fb}")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        calls = [{"name": p["functionCall"]["name"], "args": p["functionCall"].get("args") or {}}
                 for p in parts if "functionCall" in p]
        return LLMResponse(text=text.strip(), function_calls=calls, parts=parts, model=model,
                           input_tokens=inp, output_tokens=out, cost_usd=estimate_cost(model, inp, out),
                           latency_ms=latency)


class ScriptedLLM(BaseLLM):
    """Deterministic stand-in used by unit tests. `script` is a callable that
    receives (contents, tools, purpose) and returns an LLMResponse."""

    def __init__(self, script: Callable[[list, list | None, str], LLMResponse]):
        self.script = script
        self.calls: list[dict] = []

    def generate(self, contents, *, system="", tools=None, model=None, purpose="agent", case_id=None,
                 run_id=None, json_schema=None, temperature=None, thinking_budget=None) -> LLMResponse:
        self.calls.append({"contents": contents, "tools": tools, "purpose": purpose, "system": system})
        resp = self.script(contents, tools, purpose)
        if not resp.parts:
            resp.parts = ([{"text": resp.text}] if resp.text else []) + [
                {"functionCall": {"name": c["name"], "args": c["args"]}} for c in resp.function_calls]
        resp.model = resp.model or "scripted"
        return resp


_llm: BaseLLM | None = None


def get_llm() -> BaseLLM:
    global _llm
    if _llm is None:
        _llm = GeminiLLM()
    return _llm


def set_llm(llm: BaseLLM | None) -> None:
    """Dependency injection hook for tests / evals."""
    global _llm
    _llm = llm
