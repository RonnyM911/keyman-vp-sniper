"""CLI entrypoint for monitoring @K3ymaN, checking a video, and calibrating coordinates."""

from __future__ import annotations

import argparse
import base64
import ctypes
import dataclasses
import json
import logging
import shutil
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from keyman_sniper.config import ChannelConfig, Settings, load_settings
from keyman_sniper.gemini_extractor import extract_code_with_gemini
from keyman_sniper.redeemer import redeem_code
from keyman_sniper.state import SeenStore
from keyman_sniper.storyboard import scan_storyboard
from keyman_sniper.watcher import extract_code_from_description, fetch_latest_video


def process_video(video_url: str, settings: Settings, dry_run: bool = True) -> str | None:
    """Extract VP code from description (0 tokens), sb0 storyboard, or Gemini API."""
    desc_code = extract_code_from_description(video_url)
    if desc_code:
        print(f"[desc] Found code in description: {desc_code}")
        report = redeem_code(desc_code, settings, dry_run=dry_run, video_url=video_url)
        print(f"[redeem] code={desc_code} | {report}")
        return desc_code

    print(f"[scan] Storyboard sb0 pass: {video_url}")
    hit = scan_storyboard(video_url)

    final_code: str | None = None
    hint_ts: float | None = None

    if hit is not None:
        print(f"[sb0] Candidate {hit.code} at ~{hit.timestamp_sec:.1f}s")
        final_code = hit.code
        hint_ts = hit.timestamp_sec
        if not dry_run and settings.gemini_api_key:
            # Copy sb0 candidate immediately so even if Gemini fails/lags, clipboard is ready.
            redeem_code(hit.code, settings, dry_run=True, video_url=video_url)

    if settings.gemini_api_key:
        print(f"[gemini] Calling {settings.gemini_model} (hint_ts={hint_ts})...")
        gem = extract_code_with_gemini(
            video_url=video_url,
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            hint_timestamp_sec=hint_ts,
        )
        if gem is not None:
            print(f"[gemini] Verified code: {gem.code}")
            final_code = gem.code
        else:
            print("[gemini] No code returned (keeping sb0 candidate if present).")
    elif hit is None:
        print("[warn] GEMINI_API_KEY is not set and sb0 found no dark insert.")

    if final_code is None:
        print("[done] No VP code detected in this video.")
        return None

    report = redeem_code(final_code, settings, dry_run=dry_run, video_url=video_url)
    print(f"[redeem] code={final_code} | {report}")
    return final_code


def _target_channels(settings: Settings) -> tuple[ChannelConfig, ...]:
    if settings.channels:
        return settings.channels
    return (ChannelConfig(settings.channel_handle, settings.channel_id),)


def watch_step(settings: Settings, store: SeenStore, seed_if_empty: bool = True) -> str | None:
    """Check all configured channels once for new uploads; process unseen ones."""
    last_code: str | None = None
    for ch in _target_channels(settings):
        latest = fetch_latest_video(ch.handle, ch.channel_id)
        if latest is None:
            print(f"[watch] Failed to fetch videos for {ch.handle}; will retry.")
            continue

        ch_key = ch.handle.lstrip("@").lower()
        if seed_if_empty and not store.has_channel(ch_key):
            if not store.has(latest.video_id):
                store.mark_channel(ch_key, latest.video_id, code=None)
                print(f"[watch] Seeded initial latest video for {ch.handle}: {latest.video_id} ({latest.title})")
            else:
                store.mark_channel(ch_key, latest.video_id, code=None)
            continue

        if store.has(latest.video_id):
            continue

        print(f"[watch] NEW VIDEO on {ch.handle}: {latest.title} ({latest.url})")
        code = process_video(latest.url, settings, dry_run=False)
        store.mark_channel(ch_key, latest.video_id, code=code)
        if code:
            last_code = code
    return last_code


def _set_low_priority() -> None:
    """Lower Windows process priority so background polling/OCR never lags games."""
    if sys.platform != "win32":
        return
    try:
        below_normal = 0x00004000
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.kernel32.SetPriorityClass(handle, below_normal)
    except Exception:
        pass


def _setup_windowless_logging(log_path: Path) -> None:
    """When launched via pythonw.exe (no console), route stdout/stderr to a rotating log."""
    if sys.stdout is not None:
        return
    handler = RotatingFileHandler(log_path, maxBytes=512 * 1024, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger = logging.getLogger("keyman_sniper.stdout")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)

    class _StreamAdapter:
        def write(self, msg: str) -> int:
            clean = msg.rstrip()
            if clean:
                logger.info(clean)
            return len(msg)

        def flush(self) -> None:
            handler.flush()

    adapter = _StreamAdapter()
    sys.stdout = adapter  # type: ignore[assignment]
    sys.stderr = adapter  # type: ignore[assignment]


def watch_loop(
    settings: Settings,
    store: SeenStore,
    once: bool = False,
    process_latest: bool = False,
) -> None:
    """Poll the channel for new uploads continuously or once."""
    seed_flag = not process_latest
    if once:
        watch_step(settings, store, seed_if_empty=seed_flag)
        return

    _set_low_priority()
    handles = ", ".join(ch.handle for ch in _target_channels(settings))
    print(
        f"[watch] Monitoring {handles} "
        f"every {settings.poll_interval_sec}s | mode={settings.target_mode}"
    )
    while True:
        try:
            watch_step(settings, store, seed_if_empty=seed_flag)
        except KeyboardInterrupt:
            print("\n[watch] Stopped by user.")
            break
        except Exception as exc:
            print(f"[watch] Unexpected error: {exc}")
        time.sleep(settings.poll_interval_sec)


def _find_chrome_exe() -> str | None:
    """Locate an installed Google Chrome binary on Windows/PATH."""
    candidates = [
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for cand in candidates:
        if cand and Path(cand).exists():
            return str(cand)
    return None


def riot_login(settings: Settings) -> None:
    """Open Riot Redeem page in the persistent profile for one-time sign-in."""
    profile_dir = (settings.browser_profile_dir or Path("riot-profile")).resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)
    print(f"Открываю {settings.redeem_url} (профиль: {profile_dir}).")
    print("Войди в свой аккаунт Riot в открывшемся окне, затем полностью закрой это окно Chrome — сессия сохранится.")

    chrome_exe = _find_chrome_exe()
    if chrome_exe:
        proc = subprocess.Popen(
            [
                chrome_exe,
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                settings.redeem_url,
            ]
        )
        proc.wait()
        return

    from playwright.sync_api import sync_playwright
    from keyman_sniper.redeemer import launch_browser_context

    with sync_playwright() as p:
        ctx = launch_browser_context(p, profile_dir)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(settings.redeem_url, wait_until="domcontentloaded", timeout=30000)
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        ctx.close()


def calibrate_coords(store: SeenStore) -> None:
    """Record mouse cursor coordinates after a 5-second countdown for client mode."""
    import pyautogui

    print("Наведи курсор на поле ввода кода в Valorant — замер через 5 секунд...")
    for sec in range(5, 0, -1):
        print(f"  {sec}...")
        time.sleep(1)
    x, y = pyautogui.position()
    store.save_coords(x, y)
    print(f"Сохранены координаты ({x}, {y}) в {store.path}. Можно также указать CLIENT_COORDS={x},{y} в .env.")


def filter_storage_state(state: dict, allowed_suffix: str = "riotgames.com") -> dict:
    """Keep only Riot cookies/origins so unrelated accounts (Google, Steam, ...) never leave this PC."""
    from urllib.parse import urlparse

    def domain_ok(domain: str) -> bool:
        host = domain.lstrip(".").lower()
        return host == allowed_suffix or host.endswith("." + allowed_suffix)

    cookies = [c for c in state.get("cookies", []) if domain_ok(str(c.get("domain", "")))]
    origins = [
        o for o in state.get("origins", []) if domain_ok(urlparse(str(o.get("origin", ""))).hostname or "")
    ]
    return {"cookies": cookies, "origins": origins}


def export_riot_state(settings: Settings, out_path: Path = Path("riot_storage_state.b64")) -> Path:
    """Export logged-in Riot cookies/storage_state from riot-profile to base64 file."""
    from playwright.sync_api import sync_playwright
    from keyman_sniper.redeemer import launch_browser_context

    profile_dir = (settings.browser_profile_dir or Path("riot-profile")).resolve()
    if not profile_dir.exists():
        raise RuntimeError(f"Profile directory not found: {profile_dir}. Run `riot-login` first.")

    with sync_playwright() as p:
        ctx = launch_browser_context(p, profile_dir)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(settings.redeem_url, wait_until="domcontentloaded", timeout=30000)
            if page.locator("[data-riotbar-link-id='login']:visible").count() > 0:
                raise RuntimeError("Riot account is not signed in inside riot-profile; run `riot-login` first.")
            state = filter_storage_state(ctx.storage_state())
        finally:
            ctx.close()

    encoded = base64.b64encode(json.dumps(state).encode("utf-8")).decode("ascii")
    out_path.write_text(encoded, encoding="utf-8")
    print(f"Экспортирована сессия Riot в {out_path} ({len(state.get('cookies', []))} cookies).")
    return out_path


def _with_store_coords(settings: Settings, store: SeenStore) -> Settings:
    if settings.client_coords is not None:
        return settings
    saved = store.load_coords()
    if saved is None:
        return settings
    return dataclasses.replace(settings, client_coords=saved)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="keyman-sniper", description="K3ymaN Valorant VP code sniper")
    parser.add_argument("--env", type=Path, default=None, help="Optional path to .env file")
    sub = parser.add_subparsers(dest="command", required=True)

    p_watch = sub.add_parser("watch", help="Monitor @K3ymaN for new videos")
    p_watch.add_argument("--once", action="store_true", help="Check once and exit (ideal for cron/GitHub Actions)")
    p_watch.add_argument(
        "--process-latest",
        action="store_true",
        help="On an empty state.json, also analyze the current latest video instead of seeding",
    )

    p_check = sub.add_parser("check", help="Test extraction on a specific YouTube URL")
    p_check.add_argument("url", help="YouTube video URL")
    p_check.add_argument("--redeem", action="store_true", help="Actually run remote notify / browser / client paste")

    sub.add_parser("calibrate", help="Save mouse coordinates for Valorant client input box")
    sub.add_parser("riot-login", help="Sign in once to Riot Games inside the persistent browser profile")
    sub.add_parser("export-riot-state", help="Export Riot session cookies from riot-profile to riot_storage_state.b64")
    return parser


def main(argv: list[str] | None = None) -> int:
    _setup_windowless_logging(Path("sniper.log"))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    settings = load_settings(args.env)
    store = SeenStore(settings.state_path)
    settings = _with_store_coords(settings, store)

    if args.command == "watch":
        watch_loop(settings, store, once=args.once, process_latest=args.process_latest)
        return 0
    if args.command == "check":
        process_video(args.url, settings, dry_run=not args.redeem)
        return 0
    if args.command == "calibrate":
        calibrate_coords(store)
        return 0
    if args.command == "riot-login":
        riot_login(settings)
        return 0
    if args.command == "export-riot-state":
        export_riot_state(settings)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
