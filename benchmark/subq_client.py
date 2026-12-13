"""Minimal SubQ Savant client: streaming, 429/5xx exponential backoff, usage capture.
Key read from SUBQ_API_KEY; never written."""
from __future__ import annotations
import json, os, random, time
import requests
URL = "https://api.subq.ai/v1/chat/completions"
MODEL = "subq-savant-1.4"

def call(prompt: str, *, max_tokens: int, reasoning_effort: str | None = "high", temperature: float = 1,
         timeout: int = 1800, max_attempts: int = 6, system: str | None = None) -> dict:
    key = os.environ["SUBQ_API_KEY"]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    body = {"model": MODEL, "messages": msgs, "temperature": temperature, "max_tokens": max_tokens,
            "stream": True, "stream_options": {"include_usage": True}}
    if reasoning_effort:
        body["reasoning_effort"] = reasoning_effort
    attempts = []
    for a in range(1, max_attempts + 1):
        t0 = time.time(); rec = {"attempt": a}
        try:
            with requests.post(URL, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                               json=body, stream=True, timeout=(30, 600)) as r:
                rec["http_status"] = r.status_code
                if r.status_code != 200:
                    rec["error_body_head"] = r.text[:300]
                    attempts.append(rec)
                    if r.status_code == 429 or r.status_code >= 500:
                        ra = r.headers.get("retry-after")
                        time.sleep(float(ra) if ra and ra.replace('.', '', 1).isdigit() else min(120, 2 ** a * 3) + random.random() * 3)
                        continue
                    break
                parts, usage, finish, rid, reasoning_chunks = [], None, None, None, 0
                for line in r.iter_lines(decode_unicode=True):
                    if time.time() - t0 > timeout:
                        raise TimeoutError("deadline")
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    ch = json.loads(data)
                    rid = ch.get("id") or rid
                    if ch.get("usage"):
                        usage = ch["usage"]
                    for c in ch.get("choices") or []:
                        dl = c.get("delta") or {}
                        if dl.get("content"):
                            parts.append(dl["content"])
                        if dl.get("reasoning") or dl.get("reasoning_content"):
                            reasoning_chunks += 1
                        if c.get("finish_reason"):
                            finish = c["finish_reason"]
                rec.update(latency_s=round(time.time() - t0, 2), finish_reason=finish)
                attempts.append(rec)
                u = usage or {}
                return {"ok": True, "content": "".join(parts), "finish_reason": finish, "response_id": rid,
                        "usage": {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
                                  "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                                  "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                                  "total_tokens": u.get("total_tokens")},
                        "latency_s": rec["latency_s"], "reasoning_present": reasoning_chunks > 0,
                        "request": {k: v for k, v in body.items() if k != "messages"}, "attempts": attempts}
        except Exception as e:  # network / deadline
            rec.update(exception=type(e).__name__, latency_s=round(time.time() - t0, 2))
            attempts.append(rec)
            time.sleep(min(120, 2 ** a * 3))
    return {"ok": False, "attempts": attempts, "request": {k: v for k, v in body.items() if k != "messages"}}
