from keyman_sniper.gemini_extractor import (
    GeminiResult,
    build_video_input_item,
    extract_code_with_gemini,
    parse_gemini_response,
)


def test_parse_gemini_response_json_and_fenced_fallback():
    raw = '```json\n{"code": "RA-7VHMCLPEQ58GC3YG", "timestamp_sec": 387}\n```'
    res = parse_gemini_response(raw)
    assert res == GeminiResult(code="RA-7VHMCLPEQ58GC3YG", timestamp_sec=387.0, raw_text=raw)
    assert parse_gemini_response('{"code": null}') is None
    assert parse_gemini_response("not json at all") is None


def test_build_video_input_item_clipped_vs_agentic():
    clipped = build_video_input_item("https://www.youtube.com/watch?v=abc", hint_timestamp_sec=387.0, use_clipping=True)
    assert clipped["processing"] == {
        "type": "static",
        "start_offset": "372s",
        "end_offset": "402s",
        "content_layers": ["frames"],
    }
    agentic = build_video_input_item("https://www.youtube.com/watch?v=abc", hint_timestamp_sec=None, use_clipping=False)
    assert agentic["processing"] == "agentic"


def test_extract_code_with_gemini_handles_error_cleanly(monkeypatch):
    def broken_post(api_key: str, payload: dict) -> dict:
        raise RuntimeError("429 quota exceeded")

    monkeypatch.setattr("keyman_sniper.gemini_extractor._post_interaction", broken_post)
    assert extract_code_with_gemini("https://www.youtube.com/watch?v=abc", api_key="k") is None


def test_extract_code_with_gemini_falls_back_from_clipping_to_agentic(monkeypatch):
    calls: list[dict] = []

    def fake_post(api_key: str, payload: dict) -> dict:
        calls.append(payload)
        if len(calls) == 1:
            raise ValueError("400 INVALID_ARGUMENT: clipping unsupported on youtube url")
        return {
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": '{"code": "RA-7VHMCLPEQ58GC3YG", "timestamp_sec": 387}'}],
                }
            ]
        }

    monkeypatch.setattr("keyman_sniper.gemini_extractor._post_interaction", fake_post)
    res = extract_code_with_gemini("https://www.youtube.com/watch?v=abc", api_key="k", hint_timestamp_sec=387.0)
    assert res is not None
    assert res.code == "RA-7VHMCLPEQ58GC3YG"
    assert len(calls) == 2
    assert calls[0]["input"][0]["processing"]["type"] == "static"
    assert calls[1]["input"][0]["processing"] == "agentic"


def test_extract_code_with_gemini_falls_back_on_503(monkeypatch):
    models_tried: list[str] = []

    def fake_post(api_key: str, payload: dict) -> dict:
        models_tried.append(payload["model"])
        if len(models_tried) == 1:
            raise ValueError("503 service_unavailable")
        return {
            "outputs": [
                {"type": "text", "text": '{"code": "RA-7VHMCLPEQ58GC3YG", "timestamp_sec": 386}'}
            ]
        }

    monkeypatch.setattr("keyman_sniper.gemini_extractor._post_interaction", fake_post)
    res = extract_code_with_gemini("https://www.youtube.com/watch?v=abc", api_key="k", model="gemini-4-hydrogen")
    assert res is not None
    assert res.code == "RA-7VHMCLPEQ58GC3YG"
    assert models_tried == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
