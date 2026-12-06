"""Stage 1 fast storyboard (sb0) dark-frame scanner with RapidOCR."""

from __future__ import annotations

import concurrent.futures
import json
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    import numpy as np

from keyman_sniper.config import CODE_PATTERN

OcrCallable = Callable[["np.ndarray"], tuple[list[Any] | None, Any]]

_OCR_SINGLETON: OcrCallable | None = None


@dataclass(frozen=True)
class StoryboardHit:
    """Candidate VP code and approximate timestamp found in storyboard."""

    code: str
    timestamp_sec: float


def _get_ocr() -> OcrCallable:
    global _OCR_SINGLETON
    if _OCR_SINGLETON is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_SINGLETON = RapidOCR()
    return _OCR_SINGLETON


def extract_storyboard_fragments(info: dict[str, Any]) -> tuple[list[dict[str, Any]], int, int]:
    """Return (fragments, rows, cols) for sb0 storyboard, or ([], 3, 3) when missing."""
    formats = info.get("formats") or []
    for fmt_id in ("sb0", "sb1"):
        for fmt in formats:
            if isinstance(fmt, dict) and fmt.get("format_id") == fmt_id:
                frags = fmt.get("fragments") or []
                if isinstance(frags, list) and frags:
                    rows = int(fmt.get("rows") or 3)
                    cols = int(fmt.get("columns") or 3)
                    return frags, rows, cols
    return [], 3, 3


def is_dark_insert_frame(frame: np.ndarray) -> bool:
    """Return True if frame matches a dark full-screen insert with bright text."""
    return float(frame.mean()) < 35.0 and int(frame.max()) > 150


def scan_storyboard_grid(
    sheets: list["np.ndarray"],
    durations: list[float],
    rows: int = 3,
    cols: int = 3,
    ocr_fn: OcrCallable | None = None,
) -> StoryboardHit | None:
    """Scan storyboard grid images for a dark RA- code frame and return first hit."""
    import cv2

    ocr = ocr_fn or _get_ocr()
    elapsed = 0.0
    cells_per_sheet = max(1, rows * cols)

    for sheet, sheet_dur in zip(sheets, durations):
        if sheet is None or sheet.size == 0:
            elapsed += sheet_dur
            continue
        h, w = sheet.shape[:2]
        ch, cw = h // rows, w // cols
        cell_dur = sheet_dur / cells_per_sheet if sheet_dur > 0 else 10.0

        for r in range(rows):
            for c in range(cols):
                cell = sheet[r * ch : (r + 1) * ch, c * cw : (c + 1) * cw]
                if not is_dark_insert_frame(cell):
                    continue
                upscaled = cv2.resize(cell, (640, 360), interpolation=cv2.INTER_CUBIC)
                res, _ = ocr(upscaled)
                if not res:
                    continue
                joined = " ".join(str(item[1]) for item in res if len(item) >= 2).upper()
                match = CODE_PATTERN.search(joined)
                if match:
                    idx = r * cols + c
                    ts = round(elapsed + (idx + 0.5) * cell_dur, 2)
                    return StoryboardHit(code=match.group(1), timestamp_sec=ts)

        elapsed += sheet_dur
    return None


def _fetch_video_info(video_url: str, timeout: float = 20.0) -> dict[str, Any] | None:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--skip-download", "--no-playlist", "-J", video_url],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return json.loads(proc.stdout)
    except Exception:
        return None


def _download_sheet(url: str, timeout: float = 10.0) -> "np.ndarray | None":
    import cv2
    import numpy as np

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        arr = np.frombuffer(data, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    except Exception:
        return None


def scan_storyboard(video_url: str) -> StoryboardHit | None:
    """Fetch sb0 storyboard sheets for video_url and scan dark frames for an RA- code."""
    info = _fetch_video_info(video_url)
    if not info:
        return None
    frags, rows, cols = extract_storyboard_fragments(info)
    if not frags:
        return None

    urls = [str(f.get("url", "")) for f in frags]
    durations = [float(f.get("duration") or 90.0) for f in frags]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        sheets = list(pool.map(_download_sheet, urls))

    return scan_storyboard_grid(sheets, durations, rows=rows, cols=cols)
