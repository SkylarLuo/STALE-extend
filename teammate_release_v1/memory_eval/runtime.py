"""Externally instrument the existing SDK injection point, including native retries."""
from collections import deque
import json
import random
import threading
import time
from types import SimpleNamespace


class BudgetExceeded(RuntimeError):
    pass


class Quota:
    """Shared rolling admission across methods and native parallel workers.

    TPM reserves estimated INPUT tokens (UTF-8 bytes plus framing overhead),
    then reconciles provider prompt usage. It is not an exact provider tokenizer.
    request_budget is an explicit per-invocation remaining allowance, not an RPD clock.
    """
    def __init__(self, rpm=None, tpm=None, request_budget=None, clock=time.monotonic, sleep=time.sleep):
        for value in (rpm, tpm, request_budget):
            if value is not None and value <= 0:
                raise ValueError("Quota values must be positive")
        self.rpm, self.tpm, self.request_budget = rpm, tpm, request_budget
        self.clock, self.sleep = clock, sleep
        self.window, self.attempts, self.next_at = deque(), 0, 0.0
        self.lock = threading.Lock()

    def acquire(self, estimate):
        if self.tpm is not None and estimate > self.tpm:
            raise BudgetExceeded("One estimated request exceeds configured TPM")
        while True:
            with self.lock:
                if self.request_budget is not None and self.attempts >= self.request_budget:
                    raise BudgetExceeded("Configured request budget exhausted")
                now = self.clock()
                while self.window and now - self.window[0][0] >= 60.01:
                    self.window.popleft()
                delay = max(0, self.next_at - now)
                if self.rpm is not None and len(self.window) >= self.rpm:
                    delay = max(delay, self.window[0][0] + 60.01 - now)
                if self.tpm is not None and sum(r[1] for r in self.window) + estimate > self.tpm:
                    delay = max(delay, self.window[0][0] + 60.01 - now)
                if delay <= 0:
                    self.attempts += 1
                    reservation = [now, estimate, self.attempts]
                    self.window.append(reservation)
                    self.next_at = now + (60.01 / self.rpm if self.rpm else 0)
                    return reservation
            self.sleep(delay)

    def reconcile(self, reservation, prompt_tokens):
        if isinstance(prompt_tokens, int) and prompt_tokens >= 0:
            with self.lock:
                reservation[1] = prompt_tokens

    def cooldown(self, seconds):
        with self.lock:
            self.next_at = max(self.next_at, self.clock() + seconds)


def retry_delay(exc, fallback):
    """Inspect structured retry hints without printing provider error bodies."""
    values = []
    headers = getattr(getattr(exc, "response", None), "headers", {})
    try:
        values.append(float(headers.get("retry-after", "0")))
    except (TypeError, ValueError):
        pass
    body = getattr(exc, "body", {})
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        for detail in body.get("error", body).get("details", []):
            value = detail.get("retryDelay")
            if isinstance(value, str) and value.endswith("s"):
                try:
                    values.append(float(value[:-1]))
                except ValueError:
                    pass
    return max([fallback, *values])


def redactor(secrets):
    secrets = [s for s in secrets if s]
    def redact(value):
        if isinstance(value, str):
            for secret in secrets:
                value = value.replace(secret, "[REDACTED]")
        elif isinstance(value, dict):
            value = {k: redact(v) for k, v in value.items()}
        elif isinstance(value, (list, tuple)):
            value = [redact(v) for v in value]
        return value
    return redact


class ContextClient:
    def __init__(self, client, local):
        self.client, self.local = client, local

    def __getattr__(self, name):
        target = getattr(self.client, name)
        if name not in {"call_json", "call_text", "call_json_with_schema"}:
            return target
        def call(*args, **kwargs):
            previous = getattr(self.local, "meta", {})
            previous_503 = getattr(self.local, "http_503", None)
            self.local.meta = kwargs.get("extra_meta") or {}
            self.local.http_503 = {"count": 0, "error": None}
            try:
                return target(*args, **kwargs)
            finally:
                self.local.meta = previous
                self.local.http_503 = previous_503
        return call


def instrumented_factory(openai_cls, quota, journal, context, local, retry_cooldown=60):
    def factory(**credentials):
        sdk = openai_cls(**credentials)
        def create(**kwargs):
            state = getattr(local, "http_503", None)
            if state is None:
                state = local.http_503 = {"count": 0, "error": None}
            # Native schema fallback must not start another request cycle after three 503s.
            if state["count"] >= 3:
                raise state["error"]
            messages = kwargs.get("messages", [])
            estimate = len(json.dumps(messages, ensure_ascii=False).encode("utf-8")) + 64
            reservation = quota.acquire(estimate)
            metadata = {**context, **getattr(local, "meta", {})}
            attempt = reservation[2]
            journal.emit({"event": "llm_request", **metadata, "attempt": attempt,
                          "model": kwargs.get("model"), "messages": messages,
                          "estimated_input_tokens": estimate, "estimate_method": "utf8_bytes_plus_64"})
            try:
                response = sdk.chat.completions.create(**kwargs)
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                backoff = None
                if status == 429:
                    quota.cooldown(retry_delay(exc, retry_cooldown))
                if status == 503:
                    state["count"] += 1
                    state["error"] = exc
                    if state["count"] < 3:
                        backoff = 60 * 2 ** (state["count"] - 1) + random.uniform(0, 2)
                        quota.cooldown(backoff)
                else:
                    state.update(count=0, error=None)
                journal.emit({"event": "llm_error", **metadata, "attempt": attempt,
                              "error_type": type(exc).__name__, "status_code": status,
                              "http_503_attempt": state["count"] if status == 503 else None,
                              "scheduled_backoff_seconds": backoff})
                raise
            state.update(count=0, error=None)
            usage = getattr(response, "usage", None)
            usage_dict = usage.model_dump() if hasattr(usage, "model_dump") else (
                {key: getattr(usage, key, None) for key in ("prompt_tokens", "completion_tokens", "total_tokens")})
            quota.reconcile(reservation, usage_dict.get("prompt_tokens"))
            journal.emit({"event": "llm_response", **metadata, "attempt": attempt,
                          "text": response.choices[0].message.content, "usage": usage_dict})
            return response
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return factory
