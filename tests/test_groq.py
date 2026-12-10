"""Offline tests of the Groq backend: the HTTP layer is faked."""

import json

import httpx
import pydantic
import pytest

from src import llm

BIG, SMALL = "openai/gpt-oss-120b", "openai/gpt-oss-20b"


def ok(content='{"ok": true}'):
    body = {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 12}}
    return httpx.Response(200, json=body)


def failed(status, message="boom", retry_after=None, **fields):
    headers = {} if retry_after is None else {"retry-after": str(retry_after)}
    return httpx.Response(status, headers=headers, json={"error": dict(message=message, **fields)})


def backend(*replies):
    """A backend that gets `replies` in order, plus what it sent and slept."""
    queue, sent, slept = list(replies), [], []

    def handle(request):
        sent.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    groq = llm.GroqBackend(api_key="test-key", transport=httpx.MockTransport(handle), sleep=slept.append)
    return groq, sent, slept


def models(sent):
    return [json.loads(r.content)["model"] for r in sent]


def test_success_asks_for_json_and_records_the_model():
    groq, sent, _ = backend(ok())
    assert groq.generate("hi", "t") == '{"ok": true}'
    assert (groq.model, groq.last_model, groq.last_tokens, groq.extra_requests) == (BIG, BIG, 12, 0)
    assert json.loads(sent[0].content)["response_format"] == {"type": "json_object"}
    assert sent[0].headers["user-agent"] == "promo-planner/1.0"


def test_short_429_sleeps_and_retries_the_same_model():
    groq, sent, slept = backend(failed(429, retry_after=7), ok())
    groq.generate("hi", "t")
    assert (models(sent), slept, groq.extra_requests) == ([BIG, BIG], [7.0], 1)


def test_long_429_rotates_without_sleeping():
    groq, sent, slept = backend(failed(429, retry_after=600), ok())
    groq.generate("hi", "t")
    assert (models(sent), slept, groq.last_model, groq.model) == ([BIG, SMALL], [], SMALL, BIG)


def test_both_limited_keeps_the_daily_wording():
    message = "Rate limit reached on tokens per day (TPD)"
    groq, sent, _ = backend(failed(429, message, 900), failed(429, message, 900))
    with pytest.raises(llm.RateLimitError, match="per day"):
        groq.generate("hi", "t")
    assert models(sent) == [BIG, SMALL]


def test_a_short_limit_is_not_reported_as_daily():
    groq, sent, slept = backend(
        failed(429, "tokens per day", 900), failed(429, "tokens per minute", 5), failed(429, "tokens per minute", 5)
    )
    with pytest.raises(llm.RateLimitError) as info:
        groq.generate("hi", "t")
    assert "per minute" in str(info.value) and "per day" not in str(info.value)
    assert (models(sent), slept, groq.extra_requests) == ([BIG, SMALL, SMALL], [5.0], 2)


@pytest.mark.parametrize("reply, words", [
    (failed(503), "503"),
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.ConnectError("refused"), "connection"),
    (failed(401, "bad key test-key"), "401"),
])
def test_other_failures_raise_llm_error_without_the_key(reply, words):
    groq, _, _ = backend(reply)
    with pytest.raises(llm.LLMError) as info:
        groq.generate("hi", "t")
    assert words in str(info.value) and "test-key" not in str(info.value)


@pytest.mark.parametrize("generation", ["{oops", None])
def test_json_validate_failed_is_an_ordinary_bad_reply(generation):
    fields = {"code": "json_validate_failed"}
    if generation:
        fields["failed_generation"] = generation
    groq, _, _ = backend(failed(400, **fields))
    assert groq.generate("hi", "t") == (generation or "")


def test_tool_call_attempt_is_an_ordinary_bad_reply():
    groq, _, _ = backend(failed(400, message="Tool choice is none, but model called a tool"))
    assert groq.generate("hi", "t") == ""


def test_unparseable_output_is_an_ordinary_bad_reply():
    groq, _, _ = backend(failed(400, message="Parsing failed. The model generated output that could not be parsed."))
    assert groq.generate("hi", "t") == ""


def test_values_wrapped_like_the_schema_are_unwrapped():
    wrapped = '{"description": "d", "properties": {"ok": true}}'
    assert llm._unwrap(wrapped) == '{"ok": true}'
    for kept in ('{"ok": true}', '{"properties": {}, "ok": true}', "not json"):
        assert llm._unwrap(kept) == kept


def test_bad_reply_fails_schema_validation():
    class Reply(pydantic.BaseModel):
        ok: bool

    groq, _, _ = backend(failed(400, code="json_validate_failed"))
    with pytest.raises(llm.LLMError, match="did not match schema"):
        llm.LLM(groq).call("hi", Reply)


def test_make_backend_follows_llm_provider(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    assert isinstance(llm.make_backend(), llm.GroqBackend)
    monkeypatch.setattr(llm, "GeminiBackend", lambda: "gemini")
    monkeypatch.delenv("LLM_PROVIDER")
    assert llm.make_backend() == "gemini"
    monkeypatch.setenv("LLM_PROVIDER", "other")
    with pytest.raises(llm.LLMError):
        llm.make_backend()
