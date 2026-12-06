"""CLI entrypoint for monitoring @K3ymaN, checking a video, and calibrating coordinates."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from keyman_sniper.config import Settings, load_settings
from keyman_sniper.gemini_extractor import extract_code_with_gemini
from keyman_sniper.redeemer import redeem_code
from keyman_sniper.state import SeenStore
from keyman_sniper.storyboard import scan_storyboard
from keyman_sniper.watcher import fetch_latest_video


def process_video(video_url: str, settings: Settings, dry_run: bool = True) -> str | None:
    """Run Stage 1 storyboard scan and Stage 2 Gemini verification/fallback on video_url."""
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


def watch_step(settings: Settings, store: SeenStore, seed_if_empty: bool = True) -> str | None:
    """Check once for a new video on the configured channel; process if unseen."""
    latest = fetch_latest_video(settings.channel_handle, settings.channel_id)
    if latest is None:
        print("[watch] Failed to fetch channel videos; will retry.")
        return None

    if seed_if_empty and store.is_empty():
        store.add(latest.video_id, code=None)
        print(f"[watch] Seeded initial latest video: {latest.video_id} ({latest.title})")
        return None

    if store.has(latest.video_id):
        return None

    print(f"[watch] NEW VIDEO DETECTED: {latest.title} ({latest.url})")
    code = process_video(latest.url, settings, dry_run=False)
    store.add(latest.video_id, code=code)
    return code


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

    print(
        f"[watch] Monitoring {settings.channel_handle} ({settings.channel_id}) "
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


def _with_store_coords(settings: Settings, store: SeenStore) -> Settings:
    if settings.client_coords is not None:
        return settings
    saved = store.load_coords()
    if saved is None:
        return settings
    return Settings(
        channel_id=settings.channel_id,
        channel_handle=settings.channel_handle,
        poll_interval_sec=settings.poll_interval_sec,
        gemini_api_key=settings.gemini_api_key,
        gemini_model=settings.gemini_model,
        target_mode=settings.target_mode,
        cdp_url=settings.cdp_url,
        redeem_url=settings.redeem_url,
        client_coords=saved,
        state_path=settings.state_path,
        auto_submit=settings.auto_submit,
        telegram_bot_token=settings.telegram_bot_token,
        telegram_chat_id=settings.telegram_chat_id,
        discord_webhook_url=settings.discord_webhook_url,
    )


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
    return parser


def main(argv: list[str] | None = None) -> int:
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
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
