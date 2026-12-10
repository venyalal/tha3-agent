"""One entry point for every LLM call: call(prompt, schema).

Two backends:
  - MockBackend: scripted replies, keyed by a "tag" string (one queue
    per kind of call: "planner.extract", "analyst.choose", ...). Used
    by every test and by `--mock` runs. Never touches the network.
  - GeminiBackend: google-genai, reading GEMINI_API_KEY and
    GEMINI_MODEL from the environment.

configure() installs one backend as the module-wide default; call()
uses it. Every call is counted; once the run hits `max_calls` (default
25), call() raises CallCapExceeded instead of making another call.
Rate limits (RateLimitError) are retried with exponential backoff, up
to `max_retries` times.
"""

import os
import time

import pydantic


class CallCapExceeded(Exception):
    pass


class LLMError(Exception):
    pass


class RateLimitError(Exception):
    pass


class MockBackend:
    """Replies come from a fixed script per tag, popped in order."""

    def __init__(self, scripts):
        self.scripts = {tag: list(replies) for tag, replies in scripts.items()}

    def generate(self, prompt, tag):
        queue = self.scripts.get(tag)
        if not queue:
            raise LLMError(f"mock backend has no scripted reply left for tag {tag!r}")
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class GeminiBackend:
    def __init__(self, api_key=None, model=None):
        import google.genai as genai

        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.client = genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"])

    def generate(self, prompt, tag):
        try:
            resp = self.client.models.generate_content(
                model=self.model, contents=prompt, config={"response_mime_type": "application/json"},
            )
        except Exception as exc:
            if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                raise RateLimitError(str(exc)) from exc
            raise LLMError(str(exc)) from exc
        usage = getattr(resp, "usage_metadata", None)
        self.last_tokens = getattr(usage, "total_token_count", None)
        return resp.text


class LLM:
    def __init__(self, backend, max_calls=25, max_retries=3, backoff_seconds=0.0):
        self.backend = backend
        self.max_calls = max_calls
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.calls = 0

    def call(self, prompt, schema, tag="default"):
        if self.calls >= self.max_calls:
            raise CallCapExceeded(f"hit the cap of {self.max_calls} calls for this run")
        attempt = 0
        while True:
            self.calls += 1
            try:
                reply = self.backend.generate(prompt, tag)
                break
            except RateLimitError:
                attempt += 1
                if attempt > self.max_retries:
                    raise
                time.sleep(self.backoff_seconds * (2 ** (attempt - 1)))
        return _parse(reply, schema)


def _parse(reply, schema):
    try:
        if isinstance(reply, str):
            return schema.model_validate_json(reply)
        return schema.model_validate(reply)
    except pydantic.ValidationError as exc:
        raise LLMError(f"reply did not match schema {schema.__name__}: {exc}") from exc


_default = None


def configure(backend, max_calls=25, max_retries=3, backoff_seconds=0.0):
    """Install `backend` as the default used by call(). Returns the LLM
    instance so callers can read .calls for the call count."""
    global _default
    _default = LLM(backend, max_calls=max_calls, max_retries=max_retries, backoff_seconds=backoff_seconds)
    return _default


def use(instance):
    """Make an existing LLM instance the default again (the app keeps one
    per run)."""
    global _default
    _default = instance


def call(prompt, schema, tag="default"):
    if _default is None:
        raise LLMError("no LLM backend configured; call llm.configure(...) first")
    return _default.call(prompt, schema, tag=tag)


def call_count():
    return _default.calls if _default else 0
