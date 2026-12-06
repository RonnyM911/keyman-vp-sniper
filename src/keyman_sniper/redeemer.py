"""Hybrid code delivery: clipboard, sound alert, Telegram/Discord push, and optional auto-paste."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

import httpx

from keyman_sniper.config import Settings


@dataclass(frozen=True)
class RedeemReport:
    """Result summary of code delivery/redemption attempt."""

    clipboard_ok: bool
    pasted: bool
    notified: bool
    mode: str
    detail: str


def copy_to_clipboard(text: str) -> bool:
    """Copy text to Windows clipboard using CF_UNICODETEXT (no external deps)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        gmem_moveable = 0x0002
        cf_unicodetext = 13

        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_int
        user32.EmptyClipboard.restype = ctypes.c_int
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.restype = ctypes.c_int

        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_int
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p

        data = text.encode("utf-16-le") + b"\x00\x00"
        h_mem = kernel32.GlobalAlloc(gmem_moveable, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)

        if not user32.OpenClipboard(None):
            kernel32.GlobalFree(h_mem)
            return False
        try:
            user32.EmptyClipboard()
            res = user32.SetClipboardData(cf_unicodetext, h_mem)
            if not res:
                kernel32.GlobalFree(h_mem)
            return bool(res)
        finally:
            user32.CloseClipboard()
    except Exception:
        return False


def beep_alert() -> None:
    """Play a short 3-tone alert on Windows."""
    if sys.platform != "win32":
        return
    try:
        import winsound

        for freq in (880, 1175, 1568):
            winsound.Beep(freq, 120)
    except Exception:
        pass


def _send_telegram(token: str, chat_id: str, text: str) -> bool:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, json={"chat_id": chat_id, "text": text, "disable_web_page_preview": False})
            return resp.status_code < 400
    except Exception:
        return False


def _send_discord(webhook_url: str, text: str) -> bool:
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(webhook_url, json={"content": text})
            return resp.status_code < 400
    except Exception:
        return False


def _select_valorant_if_prompted(page: object) -> bool:
    """If Riot prompts 'Choose a game to redeem' after submit, pick VALORANT and confirm."""
    import time

    valorant_sel = (
        "[data-testid='game-card-valorant']:visible, "
        "[data-testid*='valorant' i]:visible, "
        "[data-cy*='valorant' i]:visible, "
        "[aria-label*='valorant' i]:visible, "
        "button:has-text('VALORANT'):visible, "
        "a:has-text('VALORANT'):visible, "
        "[alt*='valorant' i]:visible"
    )
    confirm_sel = (
        "button:has-text('Выберите игру'):visible:enabled, "
        "button:has-text('Select Game'):visible:enabled, "
        "button:has-text('Подтвердить'):visible:enabled, "
        "button:has-text('Confirm'):visible:enabled, "
        "button[data-cy='submit']:visible:enabled"
    )

    for _ in range(4):
        time.sleep(0.75)
        card = page.locator(valorant_sel).first  # type: ignore[attr-defined]
        if card.count() == 0 and hasattr(page, "get_by_text"):
            card = page.get_by_text("VALORANT", exact=False).first  # type: ignore[attr-defined]
        if card.count() > 0:
            card.click(timeout=5000)
            time.sleep(0.3)
            btn = page.locator(confirm_sel).first  # type: ignore[attr-defined]
            if btn.count() > 0:
                btn.click(timeout=5000)
                return True
    return False


def launch_browser_context(playwright: object, profile_dir: object) -> object:
    """Launch a persistent browser context, preferring installed Google Chrome."""
    chromium = playwright.chromium  # type: ignore[attr-defined]
    try:
        return chromium.launch_persistent_context(str(profile_dir), headless=False, channel="chrome")
    except Exception:
        return chromium.launch_persistent_context(str(profile_dir), headless=False)


def _paste_browser(code: str, settings: Settings) -> tuple[bool, str]:
    import base64
    import json
    import time
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        own_context = False
        own_browser = None
        context = None
        try:
            browser = p.chromium.connect_over_cdp(settings.cdp_url)
            context = browser.contexts[0] if browser.contexts else browser.new_context()
        except Exception:
            if settings.riot_storage_state_b64:
                state_dict = json.loads(base64.b64decode(settings.riot_storage_state_b64).decode("utf-8"))
                own_browser = p.chromium.launch(headless=settings.headless_browser)
                context = own_browser.new_context(
                    storage_state=state_dict,
                    viewport={"width": 1280, "height": 800},
                )
                own_context = True
            else:
                if settings.browser_profile_dir is None:
                    raise
                settings.browser_profile_dir.mkdir(parents=True, exist_ok=True)
                context = launch_browser_context(p, settings.browser_profile_dir)
                own_context = True

        try:
            page = None
            for existing in context.pages:
                if "redeem" in existing.url.lower() or "riotgames.com" in existing.url.lower():
                    page = existing
                    break
            if page is None:
                page = context.new_page()
                page.goto(settings.redeem_url, wait_until="domcontentloaded", timeout=15000)

            page.bring_to_front()
            cur_url = page.url.lower()
            if "login" in cur_url or "auth.riotgames.com" in cur_url:
                return False, "Login required on Riot page; code is in clipboard."

            login_loc = page.locator("[data-riotbar-link-id='login']:visible").first
            if login_loc.count() > 0:
                # Clicking LOGIN lets Riot's ssid SSO cookie silently refresh the shop token if still valid.
                try:
                    login_loc.click(timeout=5000)
                    if hasattr(page, "wait_for_load_state"):
                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=5000)
                        except Exception:
                            pass
                    time.sleep(3)
                except Exception:
                    pass
                cur_url = page.url.lower()
                if "login" in cur_url or "auth.riotgames.com" in cur_url:
                    return False, "Riot login required; run `riot-login` once (code is in clipboard)."
                if page.locator("[data-riotbar-link-id='login']:visible").count() > 0:
                    return False, "Riot login required; run `riot-login` once (code is in clipboard)."

            # Do not attempt to bypass login walls or CAPTCHAs; hand control to user if present.
            if page.locator("iframe[src*='captcha'], iframe[src*='hcaptcha'], iframe[src*='recaptcha']").count() > 0:
                return False, "CAPTCHA detected on page; code is in clipboard for manual submit."

            input_loc = page.locator(
                "textarea[data-cy='input']:visible, "
                "textarea[aria-label='content code']:visible, "
                "input[type='text']:visible, "
                "input:not([type]):visible"
            ).first
            if input_loc.count() == 0:
                return False, "No visible code input field found (login may be required); code is in clipboard."
            input_loc.fill(code, timeout=5000)
            if settings.auto_submit:
                submit_btn = page.locator(
                    "button[data-cy='submit']:visible, "
                    "button:has-text('Redeem Code'):visible, "
                    "button[type='submit']:visible"
                ).first
                if submit_btn.count() > 0:
                    submit_btn.click(timeout=5000)
                    picked = _select_valorant_if_prompted(page)
                    if own_context:
                        time.sleep(4)
                    return True, (
                        "Filled, submitted, and selected VALORANT in browser."
                        if picked
                        else "Filled and submitted in browser."
                    )
            return True, "Filled code in browser."
        finally:
            if own_context and context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if own_browser is not None:
                try:
                    own_browser.close()
                except Exception:
                    pass


def _paste_client(code: str, settings: Settings) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Client auto-paste is only supported on Windows."
    coords = settings.client_coords
    if coords is None:
        return False, "CLIENT_COORDS not calibrated; run `calibrate` first."

    import pyautogui

    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.SetForegroundWindow.restype = ctypes.c_int

    hwnd = user32.FindWindowW(None, "VALORANT  ") or user32.FindWindowW(None, "VALORANT")
    if not hwnd:
        return False, "VALORANT window not found; code stays in clipboard."
    user32.SetForegroundWindow(hwnd)

    pyautogui.click(coords[0], coords[1])
    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "v")
    if settings.auto_submit:
        pyautogui.press("enter")
    return True, f"Pasted into client at {coords}."


def _notify_remote(code: str, settings: Settings, video_url: str | None, detail: str | None = None) -> bool:
    msg = (
        f"VP-код из ролика @K3ymaN: {code}\n"
        f"Активировать: {settings.redeem_url}"
    )
    if detail:
        msg += f"\nСтатус: {detail}"
    if video_url:
        msg += f"\nВидео: {video_url}"

    sent = False
    if settings.telegram_bot_token and settings.telegram_chat_id:
        sent = _send_telegram(settings.telegram_bot_token, settings.telegram_chat_id, msg) or sent
    if settings.discord_webhook_url:
        sent = _send_discord(settings.discord_webhook_url, msg) or sent
    return sent


def redeem_code(
    code: str,
    settings: Settings,
    dry_run: bool = False,
    video_url: str | None = None,
) -> RedeemReport:
    """Deliver extracted code via clipboard + beep, optional remote push, and optional auto-paste."""
    clip_ok = copy_to_clipboard(code)
    beep_alert()

    if dry_run:
        return RedeemReport(
            clipboard_ok=clip_ok,
            pasted=False,
            notified=False,
            mode=settings.target_mode,
            detail="Dry-run: copied to clipboard without live submit/push.",
        )

    pasted = False
    detail = "Copied to clipboard."
    if settings.target_mode == "browser":
        try:
            pasted, detail = _paste_browser(code, settings)
        except Exception as exc:
            detail = f"Browser paste unavailable ({exc}); code stays in clipboard."
    elif settings.target_mode == "client":
        try:
            pasted, detail = _paste_client(code, settings)
        except Exception as exc:
            detail = f"Client paste failed ({exc}); code stays in clipboard."

    notified = _notify_remote(code, settings, video_url, detail=detail)

    return RedeemReport(
        clipboard_ok=clip_ok,
        pasted=pasted,
        notified=notified,
        mode=settings.target_mode,
        detail=detail,
    )
