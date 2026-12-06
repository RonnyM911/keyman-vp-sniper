import numpy as np
from keyman_sniper.storyboard import (
    StoryboardHit,
    extract_storyboard_fragments,
    is_dark_insert_frame,
    scan_storyboard_grid,
)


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
    sheet[265:275, 60:260] = 255
    fake_ocr = lambda img: ([[None, "RA-7VHMCLPEQ58GC3YG", 0.99]], None)
    hit = scan_storyboard_grid([sheet], durations=[90.0], rows=3, cols=3, ocr_fn=fake_ocr)
    assert hit == StoryboardHit(code="RA-7VHMCLPEQ58GC3YG", timestamp_sec=35.0)


def test_extract_storyboard_fragments_empty_list_and_ytdlp_failure(monkeypatch):
    from keyman_sniper.storyboard import scan_storyboard

    assert extract_storyboard_fragments({"formats": [{"format_id": "sb0", "fragments": []}]}) == ([], 3, 3)
    monkeypatch.setattr("keyman_sniper.storyboard._fetch_video_info", lambda *a, **k: None)
    assert scan_storyboard("https://youtu.be/abc") is None
