"""One entry point for every LLM call: call(prompt, schema).

Backends:
  - MockBackend: scripted replies, keyed by a "tag" string (one queue
    per kind of call: "planner.extract", "analyst.choose", ...). Used
    by every test and by `--mock` runs. Never touches the network.
  - GeminiBackend: google-genai, reading GEMINI_API_KEY and
    GEMINI_MODEL from the environment.
  - GroqBackend: Groq's OpenAI-compatible HTTP API, reading
    GROQ_API_KEY. make_backend() picks it when LLM_PROVIDER=groq.

configure() installs one backend as the module-wide default; call()
uses it. Every call is counted; once the run hits `max_calls` (default
25), call() raises CallCapExceeded instead of making another call.
Rate limits (RateLimitError) are retried with exponential backoff, up
to `max_retries` times.
"""

import json
import logging
import os
import time

import httpx
import pydantic

log = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_FALLBACK_MODEL = "openai/gpt-oss-20b"
MAX_RETRY_AFTER = 90  # seconds; a longer wait means: use the other model


class CallCapExceeded(Exception):
    pass


class LLMError(Exception):
    pass


class RateLimitError(Exception):
    pass


def _unwrap(reply):
    """gpt-oss sometimes copies the shape of the JSON schema in the prompt and
    puts the values under "properties". Return the values."""
    try:
        data = json.loads(reply)
    except ValueError:
        return reply
    wrapper = {"title", "description", "type", "required", "properties", "$defs"}
    if isinstance(data, dict) and isinstance(data.get("properties"), dict) and set(data) <= wrapper:
        return json.dumps(data["properties"])
    return reply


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


class GroqBackend:
    """On a 429: wait and retry once if retry-after is short, otherwise
    move to the fallback model. extra_requests counts every HTTP request
    beyond the first of each generate() call."""

    def __init__(self, api_key=None, model=None, transport=None, sleep=time.sleep, timeout=60.0):
        self.model = model or GROQ_MODEL
        self.api_key = api_key or os.environ.get("GROQ_API_KEY")
        if not self.api_key:
            raise LLMError("GROQ_API_KEY is not set")
        headers = {"Authorization": f"Bearer {self.api_key}", "User-Agent": "promo-planner/1.0"}
        self.client = httpx.Client(headers=headers, timeout=timeout, transport=transport)
        self.sleep = sleep
        self.extra_requests = 0
        self.last_tokens = None
        self.last_model = None
        self.last_headers = {}

    def generate(self, prompt, tag):
        self.last_tokens = self.last_model = None
        limits = []
        requests = 0
        for model in dict.fromkeys([self.model, GROQ_FALLBACK_MODEL]):
            for attempt in (1, 2):
                requests += 1
                if requests > 1:
                    self.extra_requests += 1
                response = self._post(model, prompt)
                if response.status_code != 429:
                    return self._read(response, model, tag)
                message = f"{model}: {self._error(response).get('message')}"
                wait = _retry_after(response)
                if attempt == 2 or wait is None or wait > MAX_RETRY_AFTER:
                    break
                self.sleep(wait)
            limits.append(message)
        # A daily limit stops an evaluation run, so report one only if no
        # model is merely limited for a short while.
        short = [m for m in limits if not _is_daily(m)]
        raise RateLimitError("Groq 429: " + " | ".join(short or limits))

    def _post(self, model, prompt):
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": "Reply with a single JSON object."},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            response = self.client.post(GROQ_URL, json=body)
        except httpx.TimeoutException as exc:
            raise LLMError(self._scrub(f"Groq request timeout: {exc}")) from None
        except httpx.HTTPError as exc:
            raise LLMError(self._scrub(f"Groq connection error: {exc}")) from None
        self.last_headers = dict(response.headers)
        return response

    def _read(self, response, model, tag):
        if response.status_code != 200:
            error = self._error(response)
            bad_reply = (error.get("code") in ("json_validate_failed", "tool_use_failed", "output_parse_failed")
                         or "failed_generation" in error
                         or any(words in str(error.get("message")) for words in
                                ("model called a tool", "could not be parsed")))
            if response.status_code == 400 and bad_reply:
                # An ordinary bad reply: let schema validation reject it.
                self.last_model = model
                log.info("groq: %s answered %s with invalid JSON", model, tag)
                return error.get("failed_generation") or ""
            raise LLMError(f"Groq HTTP {response.status_code}: {error.get('message')}")
        try:
            data = response.json()
            reply = _unwrap(data["choices"][0]["message"]["content"] or "")
        except (ValueError, LookupError, TypeError):
            raise LLMError("Groq HTTP 200: unreadable response body") from None
        self.last_tokens = (data.get("usage") or {}).get("total_tokens")
        self.last_model = model
        log.info("groq: %s answered %s", model, tag)
        return reply

    def _error(self, response):
        """The "error" object of a failed response, with the key scrubbed."""
        try:
            error = json.loads(self._scrub(response.text))["error"]
            return error if isinstance(error, dict) else {"message": str(error)}
        except (ValueError, LookupError, TypeError):
            return {"message": self._scrub(response.text)[:500]}

    def _scrub(self, text):
        return text.replace(self.api_key, "[key]")


def _retry_after(response):
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _is_daily(message):
    text = message.lower().replace(" ", "").replace("_", "")
    return "perday" in text or "dailylimit" in text


def make_backend():
    """The backend named by LLM_PROVIDER: "gemini" (default) or "groq"."""
    provider = (os.environ.get("LLM_PROVIDER") or "gemini").strip().lower()
    if provider == "gemini":
        return GeminiBackend()
    if provider == "groq":
        return GroqBackend()
    raise LLMError(f"unknown LLM_PROVIDER {provider!r}; use 'gemini' or 'groq'")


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
