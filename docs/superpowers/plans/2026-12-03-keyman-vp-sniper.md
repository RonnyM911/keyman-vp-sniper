# Keyman VP Sniper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Windows Python CLI tool that monitors `@K3ymaN` on YouTube for new uploads, extracts Valorant VP codes (`RA-XXXXXXXXXXXXXXXX`) with minimal Gemini API free-tier usage, and delivers them via instant clipboard/sound + optional browser or client auto-paste.

**Architecture:** Idle polling inspects the channel's `/videos` HTML (`ytInitialData`) with RSS fallback using zero Gemini quota. On a new upload, Stage 1 downloads `sb0` storyboard grids (`i.ytimg.com`) and scans dark frames with `RapidOCR` to locate any `RA-...` candidate and its timestamp `T`; Stage 2 invokes `google-genai` (`gemini-4-hydrogen`) over the YouTube URL (narrow clipped interval around `T` when available, else `agentic` mode) to verify/extract exact characters, then `redeemer` immediately copies to clipboard, plays an alert, and optionally pastes into `redeem.riotgames.com` or the Valorant client.

**Tech Stack:** Python 3.10+, `google-genai`, `python-dotenv`, `yt-dlp`, `opencv-python`, `rapidocr-onnxruntime`, `PyAutoGUI`, `playwright`, `pytest`.

**Spec:** `C:\Users\Admin\.gemini\antigravity\brain\123334bc-11b6-45a0-a82c-f3cebe17440e\design.md`

## Global Constraints

- Target directory: `C:\Users\Admin\.gemini\antigravity\scratch\keyman-vp-sniper`.
- Python 3.10+ on Windows; reuse already-installed `yt-dlp`, `opencv-python`, `rapidocr-onnxruntime`, `PyAutoGUI`, `playwright`, `python-dotenv`, `pytest`; install `google-genai`.
- Channel: `@K3ymaN` (`UCXjG17d8H0MR-X2OfFZiMDA`); code regex: `RA-[A-Z0-9]{10,20}`.
- Never bypass CAPTCHAs, 2FA, login walls, or Riot Vanguard; never hardcode `GEMINI_API_KEY` (only `.env` / environment variable, `.env` in `.gitignore`).
- Zero Gemini API calls during idle polling or for already-seen `video_id`s persisted in `state.json`.
- Dry-run `check <url>` must NOT trigger live browser/client submission unless `--redeem` is explicitly passed.

## Review Focus

- First `watch` launch with no `state.json` must seed the latest existing video ID and NOT trigger extraction/redemption on old videos unless `--process-latest` is passed.
- Channel HTML missing `ytInitialData` or raising HTTP errors must fall back cleanly to YouTube RSS without crashing the polling loop.
- Brand-new upload lacking `sb0` storyboard formats (or empty `fragments`) must skip Stage 1 gracefully and proceed to Stage 2 (`GeminiExtractor`).
- Gemini API error, rate limit, or malformed non-JSON output must return `None` cleanly without losing or overwriting an already-copied Stage 1 storyboard candidate.
- Missing browser CDP endpoint or missing/blocked Valorant window must never prevent instant clipboard copy + `winsound` alert or crash the watcher loop.

---

### Task 1: Project Scaffolding, Config & State Store

**Files:**
- Create: `pyproject.toml`
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `.gitignore`
- Create: `src/keyman_sniper/__init__.py`
- Create: `src/keyman_sniper/config.py`
- Create: `src/keyman_sniper/state.py`
- Test: `tests/test_config_state.py`

**Interfaces:**
- Produces:
  - `Settings` dataclass in `config.py`: `channel_id: str`, `channel_handle: str`, `poll_interval_sec: float`, `gemini_api_key: str | None`, `gemini_model: str`, `target_mode: Literal["clipboard_only", "browser", "client"]`, `cdp_url: str`, `redeem_url: str`, `client_coords: tuple[int, int] | None`, `state_path: Path`, `auto_submit: bool`.
  - `load_settings(env_path: Path | None = None) -> Settings`
  - `CODE_PATTERN: re.Pattern[str]` (`r"\b(RA-[A-Z0-9]{10,20})\b"`)
  - `SeenStore(path: Path)` with `.load() -> set[str]`, `.has(video_id: str) -> bool`, `.add(video_id: str, code: str | None = None) -> None`, `.save_coords(x: int, y: int) -> None`, `.load_coords() -> tuple[int, int] | None`.

- [ ] **Step 1: Scaffold project files and install `google-genai`**

Create `pyproject.toml`, `requirements.txt`, `.env.example`, `.gitignore` (ignoring `.env`, `state.json`, `__pycache__/`, `.pytest_cache/`, `scratch/`), and empty `src/keyman_sniper/__init__.py`. Run `pip install google-genai` and `pip install -e .`.

- [ ] **Step 2: Write the failing test**

```python
# tests/test_config_state.py
from pathlib import Path
from keyman_sniper.config import CODE_PATTERN, load_settings
from keyman_sniper.state import SeenStore

def test_load_settings_defaults_and_env(tmp_path: Path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\nTARGET_MODE=browser\nPOLL_INTERVAL_SEC=7\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    s = load_settings(env_file)
    assert s.channel_id == "UCXjG17d8H0MR-X2OfFZiMDA"
    assert s.gemini_api_key == "test-key"
    assert s.target_mode == "browser"
    assert s.poll_interval_sec == 7.0
    assert s.gemini_model == "gemini-4-hydrogen"

def test_code_pattern_matches_ra_codes():
    assert CODE_PATTERN.search("code: RA-7VHMCLPEQ58GC3YG here").group(1) == "RA-7VHMCLPEQ58GC3YG"
    assert CODE_PATTERN.search("200VP") is None

def test_seen_store_persists_videos_and_coords(tmp_path: Path):
    store = SeenStore(tmp_path / "state.json")
    assert not store.has("abc")
    store.add("abc", "RA-1234567890ABCD")
    store.save_coords(640, 480)
    reloaded = SeenStore(tmp_path / "state.json")
    assert reloaded.has("abc")
    assert reloaded.load_coords() == (640, 480)
```

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/test_config_state.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: Implement `config.py` and `state.py`**

Implement `Settings`, `CODE_PATTERN`, and `load_settings(env_path: Path | None = None) -> Settings` in `src/keyman_sniper/config.py` using `python-dotenv`, and `SeenStore` in `src/keyman_sniper/state.py` using atomic JSON read/write.

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/test_config_state.py -v`
Expected: PASS

---

### Task 2: Channel Watcher (`watcher.py`)

**Files:**
- Create: `src/keyman_sniper/watcher.py`
- Test: `tests/test_watcher.py`

**Interfaces:**
- Consumes: `Settings` (`channel_id`, `channel_handle`, `poll_interval_sec`)
- Produces:
  - `VideoInfo(video_id: str, title: str, url: str)` dataclass
  - `parse_videos_html(html: str) -> list[VideoInfo]`
  - `parse_rss_xml(xml_text: str) -> list[VideoInfo]`
  - `fetch_latest_video(channel_handle: str, channel_id: str, timeout: float = 8.0) -> VideoInfo | None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_watcher.py
from keyman_sniper.watcher import VideoInfo, fetch_latest_video, parse_rss_xml, parse_videos_html

def test_parse_videos_html_extracts_latest():
    html = '<script>var ytInitialData = {"contents":{"twoColumnBrowseResultsRenderer":{"tabs":[{"tabRenderer":{"content":{"richGridRenderer":{"contents":[{"richItemRenderer":{"content":{"videoRenderer":{"videoId":"EBSolu9Q0Xo","title":{"runs":[{"text":"Test Video"}]}}}}}]}}}}]}}};</script>'
    videos = parse_videos_html(html)
    assert videos == [VideoInfo("EBSolu9Q0Xo", "Test Video", "https://www.youtube.com/watch?v=EBSolu9Q0Xo")]

def test_parse_rss_xml_fallback():
    xml = '''<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
      <entry><yt:videoId>vid123</yt:videoId><title>New Upload</title></entry>
    </feed>'''
    assert parse_rss_xml(xml) == [VideoInfo("vid123", "New Upload", "https://www.youtube.com/watch?v=vid123")]

def test_fetch_latest_video_falls_back_to_rss_when_html_broken(monkeypatch):
    rss = '''<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
      <entry><yt:videoId>rss999</yt:videoId><title>RSS Title</title></entry>
    </feed>'''
    def fake_get(url: str, timeout: float) -> str:
        if "/videos" in url:
            return "<html>no initial data</html>"
        return rss
    monkeypatch.setattr("keyman_sniper.watcher._http_get_text", fake_get)
    assert fetch_latest_video("@K3ymaN", "UCXjG17d8H0MR-X2OfFZiMDA") == VideoInfo(
        "rss999", "RSS Title", "https://www.youtube.com/watch?v=rss999"
    )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_watcher.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `watcher.py`**

Implement `VideoInfo`, `_http_get_text`, `parse_videos_html` (extracting `ytInitialData` JSON and walking `videoRenderer` entries cleanly), `parse_rss_xml`, and `fetch_latest_video` (trying `/videos` first for lowest latency, falling back to `feeds/videos.xml?channel_id=...` on parse failure or network error, returning `None` if both fail).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_watcher.py -v`
Expected: PASS

---

### Task 3: Stage 1 Storyboard Scanner (`storyboard.py`)

**Files:**
- Create: `src/keyman_sniper/storyboard.py`
- Test: `tests/test_storyboard.py`

**Interfaces:**
- Consumes: `CODE_PATTERN` from `config.py`
- Produces:
  - `StoryboardHit(code: str, timestamp_sec: float)` dataclass
  - `extract_storyboard_fragments(info: dict) -> tuple[list[dict], int, int]` (returns `fragments, rows, cols` for `sb0`, or `([], 3, 3)` when absent)
  - `is_dark_insert_frame(frame: np.ndarray) -> bool` (`frame.mean() < 25 and frame.max() > 150`)
  - `scan_storyboard(video_url: str) -> StoryboardHit | None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_storyboard.py
import numpy as np
from keyman_sniper.storyboard import StoryboardHit, extract_storyboard_fragments, is_dark_insert_frame, scan_storyboard_grid

def test_extract_storyboard_fragments_handles_missing_sb0():
    assert extract_storyboard_fragments({"formats": [{"format_id": "135"}]}) == ([], 3, 3)

def test_is_dark_insert_frame_distinguishes_gameplay_and_black_code_frame():
    dark_with_text = np.zeros((180, 320, 3), dtype=np.uint8)
    dark_with_text[80:100, 60:260] = 255
    assert is_dark_insert_frame(dark_with_text) is True

    pure_black = np.zeros((180, 320, 3), dtype=np.uint8)
    assert is_dark_insert_frame(pure_black) is False

    bright_gameplay = np.full((180, 320, 3), 120, dtype=np.uint8)
    assert is_dark_insert_frame(bright_gameplay) is False

def test_scan_storyboard_grid_finds_code_and_timestamp():
    sheet = np.full((540, 960, 3), 120, dtype=np.uint8)
    # Place dark insert at row 1, col 0 (index 3 in 3x3)
    sheet[180:360, 0:320] = 0
    sheet[250:290, 40:280] = 255
    fake_ocr = lambda img: ([[None, "RA-7VHMCLPEQ58GC3YG", 0.99]], None)
    hit = scan_storyboard_grid([sheet], durations=[90.0], rows=3, cols=3, ocr_fn=fake_ocr)
    assert hit == StoryboardHit(code="RA-7VHMCLPEQ58GC3YG", timestamp_sec=35.0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_storyboard.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `storyboard.py`**

Implement `StoryboardHit`, `extract_storyboard_fragments`, `is_dark_insert_frame`, `scan_storyboard_grid` (midpoint timestamp `(sheet_start + (cell_idx + 0.5) * cell_dur)`), and `scan_storyboard(video_url: str) -> StoryboardHit | None` using `yt-dlp --skip-download -J`, parallel `urllib` download of `sb0` sheets, `cv2.imdecode`, and `RapidOCR` upscaled 2x with `INTER_CUBIC`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_storyboard.py -v`
Expected: PASS

---

### Task 4: Stage 2 Gemini API Extractor (`gemini_extractor.py`)

**Files:**
- Create: `src/keyman_sniper/gemini_extractor.py`
- Test: `tests/test_gemini_extractor.py`

**Interfaces:**
- Consumes: `Settings` (`gemini_api_key`, `gemini_model`), `CODE_PATTERN`
- Produces:
  - `GeminiResult(code: str, timestamp_sec: float | None, raw_text: str)` dataclass
  - `parse_gemini_response(text: str) -> GeminiResult | None`
  - `extract_code_with_gemini(video_url: str, api_key: str, model: str = "gemini-4-hydrogen", hint_timestamp_sec: float | None = None) -> GeminiResult | None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_gemini_extractor.py
from keyman_sniper.gemini_extractor import GeminiResult, build_video_input_item, extract_code_with_gemini, parse_gemini_response

def test_parse_gemini_response_json_and_fenced_fallback():
    res = parse_gemini_response('```json\n{"code": "RA-7VHMCLPEQ58GC3YG", "timestamp_sec": 387}\n```')
    assert res == GeminiResult(code="RA-7VHMCLPEQ58GC3YG", timestamp_sec=387.0, raw_text='```json\n{"code": "RA-7VHMCLPEQ58GC3YG", "timestamp_sec": 387}\n```')
    assert parse_gemini_response('{"code": null}') is None
    assert parse_gemini_response("not json at all") is None

def test_build_video_input_item_clipped_vs_agentic():
    clipped = build_video_input_item("https://www.youtube.com/watch?v=abc", hint_timestamp_sec=387.0, use_clipping=True)
    assert clipped["processing"] == {"type": "static", "start_offset": "372s", "end_offset": "402s", "content_layers": ["visual"]}
    agentic = build_video_input_item("https://www.youtube.com/watch?v=abc", hint_timestamp_sec=None, use_clipping=False)
    assert agentic["processing"] == "agentic"

def test_extract_code_with_gemini_handles_error_cleanly(monkeypatch):
    class BrokenClient:
        def __init__(self, api_key: str): pass
        class interactions:
            @staticmethod
            def create(**kwargs):
                raise RuntimeError("429 quota exceeded")
    monkeypatch.setattr("keyman_sniper.gemini_extractor._make_client", lambda key: BrokenClient(key))
    assert extract_code_with_gemini("https://www.youtube.com/watch?v=abc", api_key="k") is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_gemini_extractor.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `gemini_extractor.py`**

Implement `GeminiResult`, `parse_gemini_response`, `build_video_input_item`, and `extract_code_with_gemini`:
- Uses `google.genai.Client(api_key=api_key).interactions.create(model=model, input=[...])`.
- When `hint_timestamp_sec` is provided, tries clipped static window `[max(0, T-15)s, T+15s]` with `"content_layers": ["visual"]` first; if the API rejects clipping on a YouTube URI (`400`/`INVALID_ARGUMENT`), automatically falls back once to `"processing": "agentic"` with the timestamp hint in the prompt.
- When `hint_timestamp_sec` is `None`, uses `"processing": "agentic"`.
- Catches API/network exceptions cleanly and returns `None`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_gemini_extractor.py -v`
Expected: PASS

---

### Task 5: Hybrid Redeemer & CLI (`redeemer.py`, `cli.py`)

**Files:**
- Create: `src/keyman_sniper/redeemer.py`
- Create: `src/keyman_sniper/cli.py`
- Test: `tests/test_redeemer_cli.py`

**Interfaces:**
- Consumes: `Settings`, `SeenStore`, `fetch_latest_video`, `scan_storyboard`, `extract_code_with_gemini`
- Produces:
  - `RedeemReport(clipboard_ok: bool, pasted: bool, mode: str, detail: str)`
  - `copy_to_clipboard(text: str) -> bool`
  - `beep_alert() -> None`
  - `redeem_code(code: str, settings: Settings, dry_run: bool = False) -> RedeemReport`
  - `process_video(video_url: str, settings: Settings, dry_run: bool = True) -> str | None`
  - `watch_step(settings: Settings, store: SeenStore, seed_if_empty: bool = True) -> str | None`
  - `main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_redeemer_cli.py
from pathlib import Path
from keyman_sniper.config import Settings
from keyman_sniper.gemini_extractor import GeminiResult
from keyman_sniper.redeemer import redeem_code
from keyman_sniper.storyboard import StoryboardHit
from keyman_sniper.cli import process_video

def _settings(tmp_path: Path, mode: str = "clipboard_only", api_key: str | None = "k") -> Settings:
    return Settings(
        channel_id="UCXjG17d8H0MR-X2OfFZiMDA",
        channel_handle="@K3ymaN",
        poll_interval_sec=10.0,
        gemini_api_key=api_key,
        gemini_model="gemini-4-hydrogen",
        target_mode=mode,
        cdp_url="http://127.0.0.1:9222",
        redeem_url="https://shop.riotgames.com/en-us/redeem/",
        client_coords=None,
        state_path=tmp_path / "state.json",
        auto_submit=False,
    )

def test_redeem_code_copies_and_alerts_even_when_browser_fails(tmp_path: Path, monkeypatch):
    copied = []
    monkeypatch.setattr("keyman_sniper.redeemer.copy_to_clipboard", lambda c: copied.append(c) or True)
    monkeypatch.setattr("keyman_sniper.redeemer.beep_alert", lambda: None)
    monkeypatch.setattr("keyman_sniper.redeemer._paste_browser", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no CDP")))
    rep = redeem_code("RA-7VHMCLPEQ58GC3YG", _settings(tmp_path, mode="browser"), dry_run=False)
    assert copied == ["RA-7VHMCLPEQ58GC3YG"]
    assert rep.clipboard_ok is True
    assert rep.pasted is False

def test_process_video_prefers_gemini_verified_code_over_sb0_on_8_vs_b(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("keyman_sniper.cli.scan_storyboard", lambda url: StoryboardHit("RA-7VHMCLPEQ5BGC3YG", 387.0))
    monkeypatch.setattr("keyman_sniper.cli.extract_code_with_gemini", lambda *a, **k: GeminiResult("RA-7VHMCLPEQ58GC3YG", 387.0, "{}"))
    redeemed = []
    monkeypatch.setattr("keyman_sniper.cli.redeem_code", lambda code, settings, dry_run=False: redeemed.append((code, dry_run)))
    code = process_video("https://youtu.be/EBSolu9Q0Xo", _settings(tmp_path), dry_run=True)
    assert code == "RA-7VHMCLPEQ58GC3YG"
    assert redeemed == [("RA-7VHMCLPEQ58GC3YG", True)]

def test_process_video_keeps_sb0_code_if_gemini_fails(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("keyman_sniper.cli.scan_storyboard", lambda url: StoryboardHit("RA-7VHMCLPEQ58GC3YG", 387.0))
    monkeypatch.setattr("keyman_sniper.cli.extract_code_with_gemini", lambda *a, **k: None)
    monkeypatch.setattr("keyman_sniper.cli.redeem_code", lambda *a, **k: None)
    assert process_video("https://youtu.be/EBSolu9Q0Xo", _settings(tmp_path), dry_run=True) == "RA-7VHMCLPEQ58GC3YG"

def test_watch_step_seeds_first_run_without_processing(tmp_path: Path, monkeypatch):
    from keyman_sniper.cli import watch_step
    from keyman_sniper.state import SeenStore
    from keyman_sniper.watcher import VideoInfo
    store = SeenStore(tmp_path / "state.json")
    monkeypatch.setattr("keyman_sniper.cli.fetch_latest_video", lambda *a, **k: VideoInfo("old1", "Old", "https://youtu.be/old1"))
    called = []
    monkeypatch.setattr("keyman_sniper.cli.process_video", lambda *a, **k: called.append(a))
    watch_step(_settings(tmp_path), store, seed_if_empty=True)
    assert store.has("old1")
    assert called == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_redeemer_cli.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `redeemer.py` and `cli.py`**

- In `redeemer.py`: implement Windows `CF_UNICODETEXT` clipboard copy via `ctypes`, `winsound.Beep`, `_paste_browser` (Playwright `connect_over_cdp` finding `redeem` tab, filling input, never touching CAPTCHAs), `_paste_client` (`ctypes` `FindWindowW` / `SetForegroundWindow` + `PyAutoGUI` click + `Ctrl+V` + optional Enter), and `redeem_code` (if `dry_run=True`, copies to clipboard + beeps ONLY and skips browser/client paste).
- In `cli.py`: implement `process_video` (runs `scan_storyboard` first; if hit, copies candidate immediately on live run, then verifies with Gemini if key set; if `sb0` misses, calls Gemini full-video `agentic`), `watch_loop` (seeds `SeenStore` on first run unless `--process-latest`), `calibrate` (5-second countdown to save cursor `(x, y)`), and `argparse` subcommands `watch`, `check`, `calibrate`.

- [ ] **Step 4: Run full test suite and live dry-run check**

Run: `pytest -v`
Expected: All tests PASS.
Run: `python -m keyman_sniper.cli check https://youtu.be/EBSolu9Q0Xo`
Expected: Detects `RA-...` from storyboard (and verifies with Gemini if `GEMINI_API_KEY` is configured), copies to clipboard without submitting live.
