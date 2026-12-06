"""YouTube channel watcher using /videos HTML parsing with RSS fallback."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

import httpx

from keyman_sniper.config import CODE_PATTERN

_INITIAL_DATA_RE = re.compile(r"(?:var\s+ytInitialData|window\[\"ytInitialData\"\])\s*=\s*")
_PLAYER_RESP_RE = re.compile(r"(?:var\s+ytInitialPlayerResponse|window\[\"ytInitialPlayerResponse\"\])\s*=\s*")
_HTTP_CLIENT: httpx.Client | None = None


@dataclass(frozen=True)
class VideoInfo:
    """Metadata for a YouTube video entry."""

    video_id: str
    title: str
    url: str


def _get_http_client() -> httpx.Client:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        _HTTP_CLIENT = httpx.Client(follow_redirects=True, headers=headers)
    return _HTTP_CLIENT


def _http_get_text(url: str, timeout: float = 8.0) -> str:
    resp = _get_http_client().get(url, timeout=timeout)
    resp.raise_for_status()
    return resp.text


def _iter_video_renderers(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    stack: list[Any] = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if "videoRenderer" in cur and isinstance(cur["videoRenderer"], dict):
                found.append(cur["videoRenderer"])
            else:
                stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(reversed(cur))
    return found


def parse_videos_html(html: str) -> list[VideoInfo]:
    """Extract ordered video entries from a YouTube /videos HTML page."""
    match = _INITIAL_DATA_RE.search(html)
    if not match:
        return []
    start = html.find("{", match.end())
    if start < 0:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(html, start)
    except json.JSONDecodeError:
        return []

    videos: list[VideoInfo] = []
    seen_ids: set[str] = set()
    for vr in _iter_video_renderers(data):
        vid = vr.get("videoId")
        if not isinstance(vid, str) or not vid or vid in seen_ids:
            continue
        seen_ids.add(vid)
        runs = (vr.get("title") or {}).get("runs") or []
        title = "".join(r.get("text", "") for r in runs if isinstance(r, dict)).strip()
        if not title:
            title = str((vr.get("title") or {}).get("simpleText") or "")
        videos.append(VideoInfo(video_id=vid, title=title, url=f"https://www.youtube.com/watch?v={vid}"))
    return videos


def parse_rss_xml(xml_text: str) -> list[VideoInfo]:
    """Extract video entries from YouTube Atom RSS feed."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }
    videos: list[VideoInfo] = []
    for entry in root.findall("atom:entry", ns):
        vid_el = entry.find("yt:videoId", ns)
        title_el = entry.find("atom:title", ns)
        if vid_el is None or not vid_el.text:
            continue
        vid = vid_el.text.strip()
        title = (title_el.text or "").strip() if title_el is not None else ""
        videos.append(VideoInfo(video_id=vid, title=title, url=f"https://www.youtube.com/watch?v={vid}"))
    return videos


def fetch_latest_video(channel_handle: str, channel_id: str | None = None, timeout: float = 8.0) -> VideoInfo | None:
    """Fetch the newest uploaded video from the channel /videos page or RSS fallback."""
    handle = channel_handle.lstrip("@")
    videos_url = f"https://www.youtube.com/@{handle}/videos"
    try:
        html = _http_get_text(videos_url, timeout=timeout)
        videos = parse_videos_html(html)
        if videos:
            return videos[0]
    except Exception:
        pass

    if not channel_id:
        return None
    rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        xml_text = _http_get_text(rss_url, timeout=timeout)
        videos = parse_rss_xml(xml_text)
        if videos:
            return videos[0]
    except Exception:
        pass
    return None


def extract_code_from_description(video_url: str, timeout: float = 8.0) -> str | None:
    """Fetch watch HTML and scan video description for an RA- code (0 Gemini tokens)."""
    try:
        html = _http_get_text(video_url, timeout=timeout)
    except Exception:
        return None
    match = _PLAYER_RESP_RE.search(html)
    if not match:
        return None
    start = html.find("{", match.end())
    if start < 0:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(html, start)
    except json.JSONDecodeError:
        return None
    desc = str((data.get("videoDetails") or {}).get("shortDescription") or "")
    code_match = CODE_PATTERN.search(desc.upper())
    return code_match.group(1) if code_match else None
