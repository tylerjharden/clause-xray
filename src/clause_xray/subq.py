from __future__ import annotations

import os
from typing import Any

import httpx

API_URL = "https://api.subq.ai/v1/chat/completions"
MODEL = "subq-savant-1.4"
TEMPERATURE = 1
REASONING_EFFORT = "high"


class SubqError(RuntimeError):
    pass


def redact(text: str, secret: str) -> str:
    if not secret:
        return text
    return text.replace(secret, "[redacted]")


def api_key_from_env() -> str:
    key = os.environ.get("SUBQ_API_KEY", "").strip()
    if not key:
        raise SubqError("Set SUBQ_API_KEY in the environment.")
    return key


def chat_body(messages: list[dict[str, str]], *, max_tokens: int | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": MODEL,
        "temperature": TEMPERATURE,
        "reasoning_effort": REASONING_EFFORT,
        "messages": messages,
    }
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if body["temperature"] != 1:
        raise SubqError("temperature must be 1")
    if body["reasoning_effort"] in {"none", "off"}:
        raise SubqError("reasoning cannot be turned off")
    return body


def chat_completion(
    messages: list[dict[str, str]],
    *,
    api_key: str,
    max_tokens: int | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    body = chat_body(messages, max_tokens=max_tokens)
    own = client is None
    http = client or httpx.Client(timeout=httpx.Timeout(600.0, connect=30.0))
    try:
        response = http.post(
            API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=body,
        )
    except httpx.HTTPError as exc:
        raise SubqError(redact(str(exc), api_key)) from None
    finally:
        if own:
            http.close()
    if response.status_code >= 400:
        raise SubqError(redact(f"SubQ returned {response.status_code}: {response.text}", api_key))
    try:
        payload = response.json()
    except ValueError:
        raise SubqError("SubQ returned a body that is not JSON.") from None
    return payload


def message_content(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise SubqError("SubQ response has no message content.") from exc
    if not isinstance(content, str) or not content.strip():
        raise SubqError("SubQ response content is empty.")
    return content
