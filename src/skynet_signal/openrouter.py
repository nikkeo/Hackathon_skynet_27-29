import asyncio
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from .artifacts import provider_schema
from .config import Settings


class ProviderError(Exception):
    def __init__(self, code: str, *, usage: dict | None = None):
        self.code = code
        self.usage = usage or {}
        super().__init__(code)  # Never include provider bodies, headers or keys.


@dataclass
class Completion:
    value: dict
    usage: dict = field(default_factory=dict)
    request_id: str | None = None
    actual_model: str | None = None


def safe_usage(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    result = {}
    for key in ["prompt_tokens", "completion_tokens", "total_tokens", "cost"]:
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
            result[key] = value
    return result


def retry_delay(header: str | None, attempt: int) -> float:
    if header:
        try:
            delay = float(header)
        except ValueError:
            try:
                delay = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError):
                delay = 2 ** attempt
        if math.isfinite(delay):
            return min(30, max(0, delay))
    return min(30, 2 ** attempt)


class OpenRouterClient:
    def __init__(self, settings: Settings, *, transport=None, sleep=asyncio.sleep):
        self.settings = settings
        self.transport = transport
        self.sleep = sleep

    async def complete(self, *, model: str, messages: list[dict], schema: dict, name: str) -> Completion:
        if self.settings.execution_backend != "openrouter":
            raise ProviderError("external_agent_mode_no_api")
        key = self.settings.openrouter_api_key.get_secret_value()
        if not key:
            raise ProviderError("api_key_missing")
        if not model.strip():
            raise ProviderError("model_missing")
        payload = {
            "model": model, "messages": messages, "stream": False,
            "max_tokens": self.settings.openrouter_max_output_tokens,
            "provider": {"require_parameters": True},
            "response_format": {"type": "json_schema", "json_schema": {
                "name": name, "strict": True, "schema": provider_schema(schema),
            }},
        }
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                   "HTTP-Referer": self.settings.openrouter_site_url,
                   "X-Title": self.settings.openrouter_app_name}
        timeout = httpx.Timeout(self.settings.openrouter_timeout_seconds, connect=10)
        async with httpx.AsyncClient(timeout=timeout, transport=self.transport, follow_redirects=False) as client:
            for attempt in range(self.settings.openrouter_max_retries + 1):
                try:
                    response = await client.post(self.settings.openrouter_base_url + "/chat/completions", headers=headers, json=payload)
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt < self.settings.openrouter_max_retries:
                        await self.sleep(retry_delay(None, attempt))
                        continue
                    raise ProviderError("transport_error_billing_unknown", usage={"billing_unknown": True, "provider_attempts": attempt + 1}) from None
                if response.status_code in {429, 500, 502, 503, 504} and attempt < self.settings.openrouter_max_retries:
                    await self.sleep(retry_delay(response.headers.get("Retry-After"), attempt))
                    continue
                if response.status_code != 200:
                    codes = {400: "unsupported_request_or_schema", 401: "authentication_failed", 402: "credits_or_budget_exhausted",
                             403: "request_forbidden", 404: "model_or_route_not_found", 429: "rate_limited"}
                    raise ProviderError(codes.get(response.status_code, "provider_http_error"))
                body = {}
                try:
                    body = response.json()
                    if not isinstance(body, dict) or body.get("error"):
                        raise ProviderError("provider_error_in_response")
                    usage = safe_usage(body.get("usage"))
                    usage["provider_attempts"] = attempt + 1
                    if attempt:
                        usage["billing_unknown"] = True
                    choice = body["choices"][0]
                    reason = choice.get("finish_reason")
                    if reason in {"length", "max_tokens"}:
                        raise ProviderError("output_truncated", usage=usage)
                    if reason not in {"stop", "end_turn"}:
                        raise ProviderError("output_not_completed", usage=usage)
                    message = choice["message"]
                    if message.get("refusal"):
                        raise ProviderError("model_refusal", usage=usage)
                    content = message["content"]
                    if not isinstance(content, str):
                        raise ProviderError("non_text_response", usage=usage)
                    value = json.loads(content)
                    if not isinstance(value, dict):
                        raise ProviderError("non_object_response", usage=usage)
                except (KeyError, IndexError, TypeError, ValueError):
                    raise ProviderError("malformed_provider_response", usage=safe_usage(body.get("usage")) if isinstance(body, dict) else {}) from None
                return Completion(value, usage, body.get("id"), body.get("model"))
        raise ProviderError("provider_unavailable")
