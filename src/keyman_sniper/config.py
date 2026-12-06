"""Configuration loading and validation for Keyman VP Sniper."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

DEFAULT_CHANNEL_ID = "UCXjG17d8H0MR-X2OfFZiMDA"
DEFAULT_CHANNEL_HANDLE = "@K3ymaN"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_REDEEM_URL = "https://shop.riotgames.com/en-us/redeem/"
DEFAULT_CDP_URL = "http://127.0.0.1:9222"

CODE_PATTERN: re.Pattern[str] = re.compile(r"\b(RA-[A-Z0-9]{10,20})\b")

TargetMode = Literal["clipboard_only", "browser", "client"]


@dataclass(frozen=True)
class ChannelConfig:
    """YouTube channel to monitor."""

    handle: str
    channel_id: str | None = None


DEFAULT_CHANNELS: tuple[ChannelConfig, ...] = (
    ChannelConfig("@K3ymaN", DEFAULT_CHANNEL_ID),
    ChannelConfig("@GirlK1d", "UCsAr97wKeaFJN_7LtbBeKtw"),
)


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment / .env."""

    channel_id: str
    channel_handle: str
    poll_interval_sec: float
    gemini_api_key: str | None
    gemini_model: str
    target_mode: TargetMode
    cdp_url: str
    redeem_url: str
    client_coords: tuple[int, int] | None
    state_path: Path
    auto_submit: bool
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    discord_webhook_url: str | None = None
    browser_profile_dir: Path | None = None
    headless_browser: bool = False
    riot_storage_state_b64: str | None = None
    channels: tuple[ChannelConfig, ...] = ()


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_coords(raw: str | None) -> tuple[int, int] | None:
    if not raw or "," not in raw:
        return None
    parts = [p.strip() for p in raw.split(",", 1)]
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return None


def _clean_opt(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip()
    return val or None


def _parse_channels(raw: str | None, fallback_handle: str, fallback_id: str) -> tuple[ChannelConfig, ...]:
    if raw and raw.strip():
        items: list[ChannelConfig] = []
        for token in raw.split(","):
            entry = token.strip()
            if not entry:
                continue
            if "=" in entry:
                h, cid = entry.split("=", 1)
                h = h.strip()
                if h and not h.startswith("@"):
                    h = f"@{h}"
                items.append(ChannelConfig(h, cid.strip() or None))
            else:
                h = entry if entry.startswith("@") else f"@{entry}"
                items.append(ChannelConfig(h, None))
        if items:
            return tuple(items)
    if fallback_handle != DEFAULT_CHANNEL_HANDLE or fallback_id != DEFAULT_CHANNEL_ID:
        return (ChannelConfig(fallback_handle, fallback_id),)
    return DEFAULT_CHANNELS


def load_settings(env_path: Path | None = None) -> Settings:
    """Load settings from optional .env file and process environment."""
    target_env = env_path if env_path is not None else Path.cwd() / ".env"
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    raw_mode = (os.environ.get("TARGET_MODE") or "clipboard_only").strip().lower()
    if raw_mode not in {"clipboard_only", "browser", "client"}:
        raw_mode = "clipboard_only"

    raw_poll = os.environ.get("POLL_INTERVAL_SEC") or "10"
    try:
        poll_interval = max(2.0, float(raw_poll))
    except ValueError:
        poll_interval = 10.0

    state_file = Path(os.environ.get("STATE_PATH") or "state.json")
    profile_raw = _clean_opt(os.environ.get("BROWSER_PROFILE_DIR")) or "riot-profile"
    ch_handle = (os.environ.get("CHANNEL_HANDLE") or DEFAULT_CHANNEL_HANDLE).strip()
    ch_id = (os.environ.get("CHANNEL_ID") or DEFAULT_CHANNEL_ID).strip()
    channels = _parse_channels(os.environ.get("CHANNELS"), ch_handle, ch_id)

    return Settings(
        channel_id=ch_id,
        channel_handle=ch_handle,
        poll_interval_sec=poll_interval,
        gemini_api_key=_clean_opt(os.environ.get("GEMINI_API_KEY")),
        gemini_model=(os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip(),
        target_mode=raw_mode,  # type: ignore[arg-type]
        cdp_url=(os.environ.get("CDP_URL") or DEFAULT_CDP_URL).strip(),
        redeem_url=(os.environ.get("REDEEM_URL") or DEFAULT_REDEEM_URL).strip(),
        client_coords=_parse_coords(os.environ.get("CLIENT_COORDS")),
        state_path=state_file,
        auto_submit=_parse_bool(os.environ.get("AUTO_SUBMIT"), default=False),
        telegram_bot_token=_clean_opt(os.environ.get("TELEGRAM_BOT_TOKEN")),
        telegram_chat_id=_clean_opt(os.environ.get("TELEGRAM_CHAT_ID")),
        discord_webhook_url=_clean_opt(os.environ.get("DISCORD_WEBHOOK_URL")),
        browser_profile_dir=Path(profile_raw),
        headless_browser=_parse_bool(os.environ.get("HEADLESS_BROWSER"), default=False),
        riot_storage_state_b64=_clean_opt(os.environ.get("RIOT_STORAGE_STATE_B64")),
        channels=channels,
    )
