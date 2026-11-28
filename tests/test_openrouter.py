import asyncio
import json

import httpx
import pytest

from skynet_signal.openrouter import OpenRouterClient, ProviderError


def reply(analysis):
    return {"id": "unit-completion", "model": "test/model", "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(analysis)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30, "cost": .01}}


def test_request_and_retry_are_bounded(settings, assets, analysis):
    settings.openrouter_max_retries = 1
    calls, sleeps = [], []
    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        body = json.loads(request.content)
        assert body["provider"]["require_parameters"] is True
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["schema"]["properties"]["outcome"]["properties"]["value"]["type"] == "string"
        return httpx.Response(200, json=reply(analysis))
    async def sleep(delay):
        sleeps.append(delay)
    client = OpenRouterClient(settings, transport=httpx.MockTransport(handler), sleep=sleep)
    result = asyncio.run(client.complete(model="test/model", messages=[], schema=assets.schema, name="analysis"))
    assert result.value == analysis and result.usage["cost"] == .01
    assert result.usage["billing_unknown"] and len(calls) == 2 and sleeps == [0]


@pytest.mark.parametrize("mode,expected", [("auth", "authentication_failed"), ("truncated", "output_truncated"),
    ("invalid_json", "malformed_provider_response"), ("refusal", "model_refusal"), ("top_error", "provider_error_in_response")])
def test_provider_errors_do_not_expose_response_text(settings, assets, analysis, mode, expected):
    def handler(request):
        body = reply(analysis)
        if mode == "auth":
            return httpx.Response(401, json={"error": {"message": "never-echo-this-secret"}})
        if mode == "truncated":
            body["choices"][0]["finish_reason"] = "length"
        elif mode == "invalid_json":
            body["choices"][0]["message"]["content"] = "never-echo-this-secret"
        elif mode == "refusal":
            body["choices"][0]["message"]["refusal"] = "never-echo-this-secret"
        elif mode == "top_error":
            body = {"error": {"message": "never-echo-this-secret"}}
        return httpx.Response(200, json=body)
    client = OpenRouterClient(settings, transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError) as caught:
        asyncio.run(client.complete(model="test/model", messages=[], schema=assets.schema, name="analysis"))
    assert caught.value.code == expected and "secret" not in str(caught.value)


def test_no_key_no_request(settings, assets):
    from pydantic import SecretStr
    settings.openrouter_api_key = SecretStr("")
    client = OpenRouterClient(settings)
    with pytest.raises(ProviderError, match="api_key_missing"):
        asyncio.run(client.complete(model="test/model", messages=[], schema=assets.schema, name="analysis"))
