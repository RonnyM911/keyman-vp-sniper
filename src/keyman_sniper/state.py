"""Persistent state store for seen YouTube video IDs and calibrated coordinates."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SeenStore:
    """JSON-backed persistence for seen video IDs and client input coordinates."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: dict[str, Any] = self._read()

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"seen": {}, "channels": {}, "client_coords": None}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"seen": {}, "channels": {}, "client_coords": None}
        if not isinstance(data, dict):
            return {"seen": {}, "channels": {}, "client_coords": None}
        if not isinstance(data.get("seen"), dict):
            data["seen"] = {}
        if not isinstance(data.get("channels"), dict):
            data["channels"] = {}
        data.setdefault("client_coords", None)
        return data

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def load(self) -> set[str]:
        """Return set of already-seen video IDs."""
        self._data = self._read()
        seen = self._data.get("seen")
        return set(seen.keys()) if isinstance(seen, dict) else set()

    def is_empty(self) -> bool:
        """Return True if no videos have been recorded yet."""
        return len(self.load()) == 0

    def has(self, video_id: str) -> bool:
        """Check whether video_id was already seen."""
        return video_id in self.load()

    def add(self, video_id: str, code: str | None = None) -> None:
        """Mark video_id as seen and optionally store extracted code."""
        self._data = self._read()
        self._data["seen"][video_id] = {
            "code": code,
            "seen_at": datetime.now(timezone.utc).isoformat(),
        }
        self._write()

    def has_channel(self, channel_key: str) -> bool:
        """Return True if this channel has already been seeded or polled."""
        self._data = self._read()
        norm = channel_key.lstrip("@").lower()
        return norm in self._data.get("channels", {})

    def mark_channel(self, channel_key: str, video_id: str, code: str | None = None) -> None:
        """Record latest video_id for channel_key and mark video_id as seen."""
        self._data = self._read()
        norm = channel_key.lstrip("@").lower()
        self._data["channels"][norm] = video_id
        self._data["seen"][video_id] = {
            "code": code,
            "seen_at": datetime.now(timezone.utc).isoformat(),
        }
        self._write()

    def save_coords(self, x: int, y: int) -> None:
        """Persist calibrated screen coordinates for client code input."""
        self._data = self._read()
        self._data["client_coords"] = [int(x), int(y)]
        self._write()

    def load_coords(self) -> tuple[int, int] | None:
        """Load persisted screen coordinates if available."""
        self._data = self._read()
        coords = self._data.get("client_coords")
        if isinstance(coords, list) and len(coords) == 2:
            return int(coords[0]), int(coords[1])
        return None
