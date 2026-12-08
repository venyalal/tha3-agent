import pytest
from pydantic import BaseModel

from src import llm


class Reply(BaseModel):
    text: str


def test_mock_backend_returns_scripted_replies_in_order():
    backend = llm.MockBackend({"greet": [{"text": "hi"}, {"text": "bye"}]})
    engine = llm.LLM(backend, max_calls=25)
    assert engine.call("p1", Reply, tag="greet").text == "hi"
    assert engine.call("p2", Reply, tag="greet").text == "bye"


def test_mock_backend_raises_when_script_runs_out():
    backend = llm.MockBackend({"greet": [{"text": "hi"}]})
    engine = llm.LLM(backend, max_calls=25)
    engine.call("p1", Reply, tag="greet")
    with pytest.raises(llm.LLMError):
        engine.call("p2", Reply, tag="greet")


def test_malformed_reply_raises_llm_error():
    backend = llm.MockBackend({"greet": [{"wrong_field": "hi"}]})
    engine = llm.LLM(backend, max_calls=25)
    with pytest.raises(llm.LLMError):
        engine.call("p1", Reply, tag="greet")


def test_call_cap_raises_after_max_calls():
    backend = llm.MockBackend({"greet": [{"text": "a"}, {"text": "b"}, {"text": "c"}]})
    engine = llm.LLM(backend, max_calls=2)
    engine.call("p1", Reply, tag="greet")
    engine.call("p2", Reply, tag="greet")
    with pytest.raises(llm.CallCapExceeded):
        engine.call("p3", Reply, tag="greet")


def test_retries_rate_limit_then_succeeds():
    backend = llm.MockBackend({"greet": [llm.RateLimitError("429"), {"text": "ok"}]})
    engine = llm.LLM(backend, max_calls=25, max_retries=3, backoff_seconds=0.0)
    assert engine.call("p1", Reply, tag="greet").text == "ok"
    assert engine.calls == 2


def test_gives_up_after_max_retries():
    backend = llm.MockBackend({"greet": [llm.RateLimitError("429")] * 5})
    engine = llm.LLM(backend, max_calls=25, max_retries=2, backoff_seconds=0.0)
    with pytest.raises(llm.RateLimitError):
        engine.call("p1", Reply, tag="greet")


def test_module_level_call_uses_configured_backend():
    backend = llm.MockBackend({"greet": [{"text": "configured"}]})
    engine = llm.configure(backend, max_calls=25)
    assert llm.call("p1", Reply, tag="greet").text == "configured"
    assert llm.call_count() == 1
    assert engine.calls == 1
