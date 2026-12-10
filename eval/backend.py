"""Wraps a model backend for the evaluation: a hard cap on total calls
counted on disk (locked, so parallel processes share one
cap), waiting between calls, a clean stop, and every raw output
saved."""

import fcntl
import json
import os
import time

from src import llm

TOTAL_CAP = 500
BACKOFF_SECONDS = [5, 10, 20, 40, 60, 120, 120, 120]
TRANSIENT = ["500", "502", "503", "504", "unavailable", "internal", "deadline", "timeout", "timed out", "connection"]


class StopRun(Exception):
    """Stop the whole evaluation. Deliberately not an LLMError, so no
    system can catch it and carry on."""


def write_json(path, data):
    """Write through a temporary file so a stop cannot leave half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, indent=1, default=str)
    os.replace(path + ".tmp", path)


def calls_used(ledger_path):
    if not os.path.exists(ledger_path):
        return 0
    with open(ledger_path) as f:
        return json.load(f)["total"]


def is_daily_limit(message):
    text = message.lower().replace(" ", "").replace("_", "")
    return "perday" in text or "dailylimit" in text


class CountedBackend:
    def __init__(self, inner, ledger_path, raw_path, cap=TOTAL_CAP, min_interval=0.0, sleep=time.sleep):
        self.inner = inner
        self.ledger_path = ledger_path
        self.raw_path = raw_path
        self.cap = cap
        self.min_interval = min_interval
        self.sleep = sleep
        self.attempts = 0
        self.tokens = None  # stays None if the backend reports no tokens

    def generate(self, prompt, tag):
        for wait in BACKOFF_SECONDS + [None]:
            self._count()
            self._pace()
            try:
                reply = self.inner.generate(prompt, tag)
            except llm.RateLimitError as exc:
                self._save(tag, prompt, error=str(exc))
                if is_daily_limit(str(exc)):
                    raise StopRun(f"daily limit reached: {exc}") from exc
                self._wait(wait, exc)
            except llm.LLMError as exc:
                self._save(tag, prompt, error=str(exc))
                if not any(word in str(exc).lower() for word in TRANSIENT):
                    raise StopRun(f"the API refused the call: {exc}") from exc
                self._wait(wait, exc)
            else:
                tokens = getattr(self.inner, "last_tokens", None)
                if tokens is not None:
                    self.tokens = (self.tokens or 0) + tokens
                self._save(tag, prompt, reply=reply, tokens=tokens)
                return reply

    def _wait(self, seconds, exc):
        if seconds is None:
            raise StopRun(f"still failing after {len(BACKOFF_SECONDS)} retries: {exc}") from exc
        self.sleep(seconds)

    def _count(self):
        os.makedirs(os.path.dirname(self.ledger_path), exist_ok=True)
        with open(self.ledger_path + ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # released when the file closes
            used = calls_used(self.ledger_path)
            if used >= self.cap:
                raise StopRun(f"total cap of {self.cap} calls reached")
            write_json(self.ledger_path, {"total": used + 1})
        self.attempts += 1

    def _pace(self):
        """Keep min_interval between call starts, across all processes."""
        with open(self.ledger_path + ".pace", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            last = float(f.read() or 0)
            self.sleep(max(0.0, min(self.min_interval, last + self.min_interval - time.time())))
            f.truncate(0)
            f.write(str(time.time()))

    def _save(self, tag, prompt, **result):
        if getattr(self.inner, "last_model", None):  # a backend that can fall back says who answered
            result["model"] = self.inner.last_model
        os.makedirs(os.path.dirname(self.raw_path), exist_ok=True)
        with open(self.raw_path, "a") as f:
            f.write(json.dumps(dict({"tag": tag, "prompt": prompt}, **result), default=str) + "\n")
