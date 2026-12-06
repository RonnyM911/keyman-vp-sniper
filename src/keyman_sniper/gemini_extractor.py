"""Stage 2 Gemini Interactions API extractor for YouTube VP gift codes."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from keyman_sniper.config import CODE_PATTERN

INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class GeminiResult:
    """Verified VP gift code extracted via Gemini API."""

    code: str
    timestamp_sec: float | None
    raw_text: str


def build_video_input_item(
    video_url: str,
    hint_timestamp_sec: float | None = None,
    use_clipping: bool = True,
) -> dict[str, Any]:
    """Build an Interactions API video input dict (clipped static window or agentic)."""
    item: dict[str, Any] = {"type": "video", "uri": video_url}
    if use_clipping and hint_timestamp_sec is not None:
        start = max(0, int(hint_timestamp_sec) - 15)
        end = int(hint_timestamp_sec) + 15
        item["processing"] = {
            "type": "static",
            "start_offset": f"{start}s",
            "end_offset": f"{end}s",
            "content_layers": ["frames"],
        }
    else:
        item["processing"] = "agentic"
    return item


def _build_prompt(hint_timestamp_sec: float | None) -> str:
    hint = ""
    if hint_timestamp_sec is not None:
        mm, ss = divmod(int(hint_timestamp_sec), 60)
        hint = f" Focus especially around {mm:02d}:{ss:02d} ({int(hint_timestamp_sec)}s)."
    return (
        "Find the Valorant VP prepaid gift code shown on a black screen insert in this video. "
        "It starts with 'RA-' followed by uppercase letters and digits (for example RA-7VHMCLPEQ58GC3YG). "
        "Inspect every character carefully (distinguish 8 vs B, 0 vs O, 1 vs I, 5 vs S)."
        f"{hint} "
        'Reply ONLY with JSON: {"code": "<RA-... or null>", "timestamp_sec": <number or null>}.'
    )


def _extract_output_text(payload: dict[str, Any]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct

    parts: list[str] = []
    for output in payload.get("outputs") or []:
        if isinstance(output, dict) and output.get("type") == "text" and isinstance(output.get("text"), str):
            parts.append(output["text"])
    if parts:
        return "".join(parts)

    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                parts.append(item["text"])
    return "".join(parts)


def parse_gemini_response(text: str) -> GeminiResult | None:
    """Parse Gemini JSON response and validate an RA- VP code."""
    if not text or not text.strip():
        return None
    fenced = _FENCE_RE.search(text)
    candidate_json = fenced.group(1) if fenced else text.strip()
    try:
        obj = json.loads(candidate_json)
    except json.JSONDecodeError:
        brace_start = text.find("{")
        if brace_start < 0:
            return None
        try:
            obj, _ = json.JSONDecoder().raw_decode(text, brace_start)
        except json.JSONDecodeError:
            return None
    if not isinstance(obj, dict):
        return None

    raw_code = obj.get("code")
    if not isinstance(raw_code, str) or not raw_code.strip():
        return None
    match = CODE_PATTERN.search(raw_code.strip().upper())
    if not match:
        return None

    ts_raw = obj.get("timestamp_sec")
    ts_val = float(ts_raw) if isinstance(ts_raw, (int, float)) else None
    return GeminiResult(code=match.group(1), timestamp_sec=ts_val, raw_text=text)


def _post_interaction(api_key: str, payload: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(INTERACTIONS_URL, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise ValueError(f"{resp.status_code} {resp.text[:300]}")
        return resp.json()


FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-4-hydrogen")


def extract_code_with_gemini(
    video_url: str,
    api_key: str,
    model: str = "gemini-3.5-flash-lite",
    hint_timestamp_sec: float | None = None,
) -> GeminiResult | None:
    """Analyze a YouTube video URL via Gemini Interactions API and return verified code."""
    if not api_key:
        return None

    prompt = _build_prompt(hint_timestamp_sec)
    attempts = [True, False] if hint_timestamp_sec is not None else [False]
    models_to_try = [model] + [m for m in FALLBACK_MODELS if m != model]

    for candidate_model in models_to_try:
        try_next_model = False
        for use_clipping in attempts:
            payload = {
                "model": candidate_model,
                "input": [
                    build_video_input_item(video_url, hint_timestamp_sec=hint_timestamp_sec, use_clipping=use_clipping),
                    {"type": "text", "text": prompt},
                ],
                "store": False,
            }
            try:
                data = _post_interaction(api_key, payload)
                raw = _extract_output_text(data)
                parsed = parse_gemini_response(raw)
                if parsed is None:
                    print(f"[gemini] {candidate_model} returned no code: {raw[:200]}")
                return parsed
            except ValueError as exc:
                msg = str(exc)
                print(f"[gemini] {candidate_model} API error: {msg[:200]}")
                if any(code in msg for code in ("503", "500", "429")):
                    try_next_model = True
                    break
                # If clipping is rejected on a YouTube URI, fall back once to agentic mode.
                if use_clipping and "400" in msg:
                    continue
                return None
            except Exception as exc:
                print(f"[gemini] {candidate_model} request error: {exc}")
                return None
        if not try_next_model:
            break
    return None
