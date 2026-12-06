from pathlib import Path

from keyman_sniper.cli import process_video, watch_step
from keyman_sniper.config import Settings
from keyman_sniper.gemini_extractor import GeminiResult
from keyman_sniper.redeemer import redeem_code
from keyman_sniper.state import SeenStore
from keyman_sniper.storyboard import StoryboardHit
from keyman_sniper.watcher import VideoInfo


def _settings(
    tmp_path: Path,
    mode: str = "clipboard_only",
    api_key: str | None = "k",
    tg_token: str | None = None,
    tg_chat: str | None = None,
) -> Settings:
    return Settings(
        channel_id="UCXjG17d8H0MR-X2OfFZiMDA",
        channel_handle="@K3ymaN",
        poll_interval_sec=10.0,
        gemini_api_key=api_key,
        gemini_model="gemini-4-hydrogen",
        target_mode=mode,  # type: ignore[arg-type]
        cdp_url="http://127.0.0.1:9222",
        redeem_url="https://shop.riotgames.com/en-us/redeem/",
        client_coords=None,
        state_path=tmp_path / "state.json",
        auto_submit=False,
        telegram_bot_token=tg_token,
        telegram_chat_id=tg_chat,
        discord_webhook_url=None,
    )


def test_redeem_code_copies_and_alerts_even_when_browser_fails(tmp_path: Path, monkeypatch):
    copied: list[str] = []
    monkeypatch.setattr("keyman_sniper.redeemer.copy_to_clipboard", lambda c: copied.append(c) or True)
    monkeypatch.setattr("keyman_sniper.redeemer.beep_alert", lambda: None)
    monkeypatch.setattr(
        "keyman_sniper.redeemer._paste_browser",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no CDP")),
    )
    rep = redeem_code("RA-7VHMCLPEQ58GC3YG", _settings(tmp_path, mode="browser"), dry_run=False)
    assert copied == ["RA-7VHMCLPEQ58GC3YG"]
    assert rep.clipboard_ok is True
    assert rep.pasted is False


def test_redeem_code_sends_telegram_notification_when_configured(tmp_path: Path, monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr("keyman_sniper.redeemer.copy_to_clipboard", lambda c: True)
    monkeypatch.setattr("keyman_sniper.redeemer.beep_alert", lambda: None)
    monkeypatch.setattr(
        "keyman_sniper.redeemer._send_telegram",
        lambda token, chat_id, text: sent.append((token, chat_id, text)) or True,
    )
    rep = redeem_code(
        "RA-7VHMCLPEQ58GC3YG",
        _settings(tmp_path, tg_token="bot1", tg_chat="999"),
        dry_run=False,
        video_url="https://youtu.be/EBSolu9Q0Xo",
    )
    assert rep.notified is True
    assert len(sent) == 1
    assert "RA-7VHMCLPEQ58GC3YG" in sent[0][2]


def test_process_video_prefers_gemini_verified_code_over_sb0_on_8_vs_b(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("keyman_sniper.cli.scan_storyboard", lambda url: StoryboardHit("RA-7VHMCLPEQ5BGC3YG", 387.0))
    monkeypatch.setattr(
        "keyman_sniper.cli.extract_code_with_gemini",
        lambda *a, **k: GeminiResult("RA-7VHMCLPEQ58GC3YG", 387.0, "{}"),
    )
    redeemed: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        "keyman_sniper.cli.redeem_code",
        lambda code, settings, dry_run=False, **kw: redeemed.append((code, dry_run)),
    )
    code = process_video("https://youtu.be/EBSolu9Q0Xo", _settings(tmp_path), dry_run=True)
    assert code == "RA-7VHMCLPEQ58GC3YG"
    assert redeemed == [("RA-7VHMCLPEQ58GC3YG", True)]


def test_process_video_keeps_sb0_code_if_gemini_fails(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("keyman_sniper.cli.scan_storyboard", lambda url: StoryboardHit("RA-7VHMCLPEQ58GC3YG", 387.0))
    monkeypatch.setattr("keyman_sniper.cli.extract_code_with_gemini", lambda *a, **k: None)
    monkeypatch.setattr("keyman_sniper.cli.redeem_code", lambda *a, **k: None)
    assert process_video("https://youtu.be/EBSolu9Q0Xo", _settings(tmp_path), dry_run=True) == "RA-7VHMCLPEQ58GC3YG"


def test_watch_step_seeds_first_run_without_processing(tmp_path: Path, monkeypatch):
    store = SeenStore(tmp_path / "state.json")
    monkeypatch.setattr(
        "keyman_sniper.cli.fetch_latest_video",
        lambda *a, **k: VideoInfo("old1", "Old", "https://youtu.be/old1"),
    )
    called: list[str] = []
    monkeypatch.setattr("keyman_sniper.cli.process_video", lambda url, *a, **k: called.append(url))
    watch_step(_settings(tmp_path), store, seed_if_empty=True)
    assert store.has("old1")
    assert called == []


def test_paste_client_aborts_when_valorant_window_not_found(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper import redeemer

    if sys.platform != "win32":
        return

    clicks: list[tuple[int, int]] = []
    fake_pyautogui = types.SimpleNamespace(
        click=lambda x, y: clicks.append((x, y)),
        hotkey=lambda *a: None,
        press=lambda *a: None,
    )
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pyautogui)

    class FakeUser32:
        class FindWindowW:
            argtypes = None
            restype = None

            def __new__(cls, *a):
                return 0

        class SetForegroundWindow:
            argtypes = None
            restype = None

            def __new__(cls, *a):
                return 0

    monkeypatch.setattr(redeemer.ctypes.windll, "user32", FakeUser32)
    s = Settings(
        channel_id="UCXjG17d8H0MR-X2OfFZiMDA",
        channel_handle="@K3ymaN",
        poll_interval_sec=10.0,
        gemini_api_key=None,
        gemini_model="gemini-4-hydrogen",
        target_mode="client",
        cdp_url="http://127.0.0.1:9222",
        redeem_url="https://shop.riotgames.com/en-us/redeem/",
        client_coords=(500, 500),
        state_path=tmp_path / "state.json",
        auto_submit=False,
    )
    ok, detail = redeemer._paste_client("RA-7VHMCLPEQ58GC3YG", s)
    assert ok is False
    assert "VALORANT" in detail
    assert clicks == []


def test_redeem_code_runs_local_paste_before_remote_notify(tmp_path: Path, monkeypatch):
    events: list[str] = []
    monkeypatch.setattr("keyman_sniper.redeemer.copy_to_clipboard", lambda c: events.append("clip") or True)
    monkeypatch.setattr("keyman_sniper.redeemer.beep_alert", lambda: events.append("beep"))
    monkeypatch.setattr(
        "keyman_sniper.redeemer._paste_browser",
        lambda *a, **k: events.append("paste") or (True, "ok"),
    )
    monkeypatch.setattr(
        "keyman_sniper.redeemer._notify_remote",
        lambda *a, **k: events.append("notify") or True,
    )
    redeem_code("RA-7VHMCLPEQ58GC3YG", _settings(tmp_path, mode="browser", tg_token="t", tg_chat="c"), dry_run=False)
    assert events == ["clip", "beep", "paste", "notify"]


def test_paste_browser_bails_on_auth_page(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    class FakePage:
        url = "https://auth.riotgames.com/login"

        def bring_to_front(self):
            pass

    class FakeContext:
        pages = [FakePage()]

    class FakeBrowser:
        contexts = [FakeContext()]

    class FakePlaywright:
        def __enter__(self):
            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(connect_over_cdp=lambda url: FakeBrowser())
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    ok, detail = _paste_browser("RA-7VHMCLPEQ58GC3YG", _settings(tmp_path, mode="browser"))
    assert ok is False
    assert "login" in detail.lower()


def test_watch_step_processes_latest_when_seed_if_empty_false(tmp_path: Path, monkeypatch):
    store = SeenStore(tmp_path / "state.json")
    monkeypatch.setattr(
        "keyman_sniper.cli.fetch_latest_video",
        lambda *a, **k: VideoInfo("vid1", "New", "https://youtu.be/vid1"),
    )
    monkeypatch.setattr("keyman_sniper.cli.process_video", lambda *a, **k: "RA-7VHMCLPEQ58GC3YG")
    code = watch_step(_settings(tmp_path), store, seed_if_empty=False)
    assert code == "RA-7VHMCLPEQ58GC3YG"
    assert store.has("vid1")


def test_paste_browser_fills_riot_textarea_and_clicks_submit_via_persistent_profile(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    actions: list[str] = []

    class FakeLocator:
        def __init__(self, selector: str):
            self.selector = selector
            self.first = self

        def count(self) -> int:
            if "captcha" in self.selector or "login" in self.selector:
                return 0
            return 1

        def fill(self, value: str, timeout: int = 5000) -> None:
            actions.append(f"fill:{self.selector}:{value}")

        def click(self, timeout: int = 5000) -> None:
            actions.append(f"click:{self.selector}")

    class FakePage:
        url = "https://shop.riotgames.com/en-us/redeem/"

        def bring_to_front(self):
            pass

        def goto(self, url: str, **kw):
            actions.append(f"goto:{url}")

        def locator(self, selector: str):
            return FakeLocator(selector)

    class FakeContext:
        pages = [FakePage()]

        def close(self):
            actions.append("close")

    class FakePlaywright:
        def __enter__(self):
            def fail_cdp(url):
                raise RuntimeError("CDP not running")

            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(
                    connect_over_cdp=fail_cdp,
                    launch_persistent_context=lambda user_data_dir, headless=False, **kw: FakeContext(),
                )
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    s = _settings(tmp_path, mode="browser")
    s = Settings(**{**s.__dict__, "auto_submit": True, "browser_profile_dir": tmp_path / "riot-profile"})
    ok, detail = _paste_browser("RA-7VHMCLPEQ58GC3YG", s)
    assert ok is True
    assert any("textarea" in a and "RA-7VHMCLPEQ58GC3YG" in a for a in actions)
    assert any(a.startswith("click:") and "submit" in a for a in actions)


def test_paste_browser_bails_when_riotbar_login_visible(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    class FakeLocator:
        def __init__(self, selector: str):
            self.selector = selector
            self.first = self

        def count(self) -> int:
            if "riotbar-link-id" in self.selector or "textarea" in self.selector:
                return 1
            return 0

        def click(self, timeout: int = 5000) -> None:
            pass

    class FakePage:
        url = "https://shop.riotgames.com/en-us/redeem/"

        def bring_to_front(self):
            pass

        def locator(self, selector: str):
            return FakeLocator(selector)

    class FakeContext:
        pages = [FakePage()]

    class FakeBrowser:
        contexts = [FakeContext()]

    class FakePlaywright:
        def __enter__(self):
            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(connect_over_cdp=lambda url: FakeBrowser())
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    ok, detail = _paste_browser("RA-7VHMCLPEQ58GC3YG", _settings(tmp_path, mode="browser"))
    assert ok is False
    assert "login" in detail.lower()


def test_paste_browser_selects_valorant_and_confirms_on_game_picker(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    actions: list[str] = []
    submitted = {"done": False}

    class FakeLocator:
        def __init__(self, selector: str):
            self.selector = selector
            self.first = self

        def count(self) -> int:
            if "captcha" in self.selector or "riotbar-link-id" in self.selector:
                return 0
            if submitted["done"] and ("valorant" in self.selector.lower() or "выберите игру" in self.selector.lower()):
                return 1
            if not submitted["done"] and ("textarea" in self.selector or "submit" in self.selector):
                return 1
            return 0

        def fill(self, value: str, timeout: int = 5000) -> None:
            actions.append(f"fill:{value}")

        def click(self, timeout: int = 5000) -> None:
            actions.append(f"click:{self.selector}")
            if "submit" in self.selector:
                submitted["done"] = True

    class FakePage:
        url = "https://shop.riotgames.com/ru-ru/redeem/"

        def bring_to_front(self):
            pass

        def wait_for_timeout(self, ms: int):
            pass

        def locator(self, selector: str):
            return FakeLocator(selector)

    class FakeContext:
        pages = [FakePage()]

    class FakeBrowser:
        contexts = [FakeContext()]

    class FakePlaywright:
        def __enter__(self):
            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(connect_over_cdp=lambda url: FakeBrowser())
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    s = Settings(**{**_settings(tmp_path, mode="browser").__dict__, "auto_submit": True})
    ok, detail = _paste_browser("RA-7VHMCLPEQ58GC3YG", s)
    assert ok is True
    assert any("game-card-valorant" in a.lower() for a in actions)
    assert any("выберите игру" in a.lower() for a in actions)


def test_paste_browser_prefers_chrome_channel_and_falls_back(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    channels_seen: list[str | None] = []

    class FakeLocator:
        def __init__(self, selector: str):
            self.selector = selector
            self.first = self

        def count(self) -> int:
            return 0 if ("captcha" in self.selector or "riotbar-link-id" in self.selector) else 1

        def fill(self, value: str, timeout: int = 5000) -> None:
            pass

        def click(self, timeout: int = 5000) -> None:
            pass

    class FakePage:
        url = "https://shop.riotgames.com/en-us/redeem/"

        def bring_to_front(self):
            pass

        def locator(self, selector: str):
            return FakeLocator(selector)

    class FakeContext:
        pages = [FakePage()]

        def close(self):
            pass

    class FakePlaywright:
        def __enter__(self):
            def fail_cdp(url):
                raise RuntimeError("no cdp")

            def launch_ctx(user_data_dir, headless=False, channel=None, **kw):
                channels_seen.append(channel)
                if channel == "chrome":
                    raise RuntimeError("chrome channel unavailable")
                return FakeContext()

            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(
                    connect_over_cdp=fail_cdp,
                    launch_persistent_context=launch_ctx,
                )
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    s = Settings(**{**_settings(tmp_path, mode="browser").__dict__, "browser_profile_dir": tmp_path / "riot-profile"})
    ok, _ = _paste_browser("RA-7VHMCLPEQ58GC3YG", s)
    assert ok is True
    assert channels_seen == ["chrome", None]


def test_riot_login_launches_native_chrome_when_available(tmp_path: Path, monkeypatch):
    from keyman_sniper import cli

    launched: list[list[str]] = []

    class FakeProc:
        def wait(self):
            return 0

    monkeypatch.setattr("keyman_sniper.cli._find_chrome_exe", lambda: r"C:\Chrome\chrome.exe")
    monkeypatch.setattr("keyman_sniper.cli.subprocess.Popen", lambda cmd: launched.append(cmd) or FakeProc())

    s = Settings(**{**_settings(tmp_path, mode="browser").__dict__, "browser_profile_dir": tmp_path / "riot-profile"})
    cli.riot_login(s)
    assert len(launched) == 1
    assert launched[0][0] == r"C:\Chrome\chrome.exe"
    assert any("--user-data-dir=" in arg for arg in launched[0])
    assert "--no-sandbox" not in launched[0]


def test_paste_browser_uses_storage_state_b64_in_headless_mode(tmp_path: Path, monkeypatch):
    import base64
    import json
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    seen_headless: list[bool] = []
    seen_states: list[dict] = []

    class FakeLocator:
        def __init__(self, selector: str):
            self.selector = selector
            self.first = self

        def count(self) -> int:
            return 0 if ("captcha" in self.selector or "riotbar-link-id" in self.selector) else 1

        def fill(self, value: str, timeout: int = 5000) -> None:
            pass

        def click(self, timeout: int = 5000) -> None:
            pass

    class FakePage:
        url = "https://shop.riotgames.com/en-us/redeem/"

        def bring_to_front(self):
            pass

        def goto(self, url: str, **kw):
            pass

        def locator(self, selector: str):
            return FakeLocator(selector)

    class FakeContext:
        pages: list = []

        def new_page(self):
            p = FakePage()
            self.pages.append(p)
            return p

        def close(self):
            pass

    class FakeBrowser:
        def new_context(self, storage_state=None, **kw):
            seen_states.append(storage_state)
            return FakeContext()

        def close(self):
            pass

    class FakePlaywright:
        def __enter__(self):
            def fail_cdp(url):
                raise RuntimeError("no cdp")

            def launch_browser(headless=False, **kw):
                seen_headless.append(headless)
                return FakeBrowser()

            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(
                    connect_over_cdp=fail_cdp,
                    launch=launch_browser,
                )
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    state_b64 = base64.b64encode(json.dumps({"cookies": [{"name": "sid", "value": "1"}], "origins": []}).encode()).decode()
    s = Settings(
        **{
            **_settings(tmp_path, mode="browser").__dict__,
            "auto_submit": True,
            "headless_browser": True,
            "riot_storage_state_b64": state_b64,
        }
    )
    ok, detail = _paste_browser("RA-7VHMCLPEQ58GC3YG", s)
    assert ok is True
    assert seen_headless == [True]
    assert seen_states == [{"cookies": [{"name": "sid", "value": "1"}], "origins": []}]


def test_redeem_code_includes_browser_status_in_telegram_message(tmp_path: Path, monkeypatch):
    sent: list[str] = []
    monkeypatch.setattr("keyman_sniper.redeemer.copy_to_clipboard", lambda c: True)
    monkeypatch.setattr("keyman_sniper.redeemer.beep_alert", lambda: None)
    monkeypatch.setattr("keyman_sniper.redeemer._paste_browser", lambda *a, **k: (True, "Filled and submitted in browser."))
    monkeypatch.setattr("keyman_sniper.redeemer._send_telegram", lambda t, c, text: sent.append(text) or True)

    redeem_code(
        "RA-7VHMCLPEQ58GC3YG",
        _settings(tmp_path, mode="browser", tg_token="bot1", tg_chat="999"),
        dry_run=False,
    )
    assert len(sent) == 1
    assert "Filled and submitted in browser." in sent[0]


def test_filter_storage_state_keeps_only_riot_domains():
    from keyman_sniper.cli import filter_storage_state

    state = {
        "cookies": [
            {"name": "ssid", "domain": "auth.riotgames.com", "value": "a"},
            {"name": "geo", "domain": "shop.riotgames.com", "value": "b"},
            {"name": "tdid", "domain": ".riotgames.com", "value": "c"},
            {"name": "SID", "domain": ".google.com", "value": "secret-google"},
            {"name": "SID", "domain": ".youtube.com", "value": "secret-yt"},
            {"name": "sessionid", "domain": "steamcommunity.com", "value": "steam"},
            {"name": "evil", "domain": "notriotgames.com", "value": "x"},
        ],
        "origins": [
            {"origin": "https://shop.riotgames.com", "localStorage": []},
            {"origin": "https://accounts.google.com", "localStorage": []},
        ],
    }
    out = filter_storage_state(state)
    assert [c["value"] for c in out["cookies"]] == ["a", "b", "c"]
    assert [o["origin"] for o in out["origins"]] == ["https://shop.riotgames.com"]


def test_paste_browser_refreshes_sso_when_login_click_clears_login_button(tmp_path: Path, monkeypatch):
    import sys
    import types
    from keyman_sniper.redeemer import _paste_browser

    actions: list[str] = []
    state = {"logged_in": False}

    class FakeLocator:
        def __init__(self, selector: str):
            self.selector = selector
            self.first = self

        def count(self) -> int:
            if "captcha" in self.selector:
                return 0
            if "riotbar-link-id" in self.selector:
                return 0 if state["logged_in"] else 1
            if "textarea" in self.selector or "submit" in self.selector:
                return 1
            return 0

        def click(self, timeout: int = 5000) -> None:
            actions.append(f"click:{self.selector}")
            if "riotbar-link-id" in self.selector:
                state["logged_in"] = True

        def fill(self, value: str, timeout: int = 5000) -> None:
            actions.append(f"fill:{value}")

    class FakePage:
        url = "https://shop.riotgames.com/en-us/redeem/"

        def bring_to_front(self):
            pass

        def wait_for_load_state(self, *a, **kw):
            pass

        def wait_for_timeout(self, ms: int):
            pass

        def locator(self, selector: str):
            return FakeLocator(selector)

    class FakeContext:
        pages = [FakePage()]

    class FakeBrowser:
        contexts = [FakeContext()]

    class FakePlaywright:
        def __enter__(self):
            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(connect_over_cdp=lambda url: FakeBrowser())
            )

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=lambda: FakePlaywright()))
    s = Settings(**{**_settings(tmp_path, mode="browser").__dict__, "auto_submit": True})
    ok, _ = _paste_browser("RA-7VHMCLPEQ58GC3YG", s)
    assert ok is True
    assert any("riotbar-link-id" in a for a in actions)
    assert "fill:RA-7VHMCLPEQ58GC3YG" in actions


def test_process_video_uses_description_code_without_calling_storyboard_or_gemini(tmp_path: Path, monkeypatch):
    sb_called = []
    gem_called = []
    redeemed = []
    monkeypatch.setattr(
        "keyman_sniper.cli.extract_code_from_description",
        lambda url: "RA-XJHNH9F9M6L96TBV",
    )
    monkeypatch.setattr("keyman_sniper.cli.scan_storyboard", lambda url: sb_called.append(url))
    monkeypatch.setattr("keyman_sniper.cli.extract_code_with_gemini", lambda *a, **k: gem_called.append(1))
    monkeypatch.setattr(
        "keyman_sniper.cli.redeem_code",
        lambda code, settings, dry_run=False, **kw: redeemed.append((code, dry_run)),
    )
    code = process_video("https://www.youtube.com/watch?v=RzkvtWdC6XM", _settings(tmp_path), dry_run=False)
    assert code == "RA-XJHNH9F9M6L96TBV"
    assert sb_called == []
    assert gem_called == []
    assert redeemed == [("RA-XJHNH9F9M6L96TBV", False)]


def test_watch_step_seeds_new_channel_without_retriggering_when_other_channel_exists(tmp_path: Path, monkeypatch):
    from keyman_sniper.config import ChannelConfig

    store = SeenStore(tmp_path / "state.json")
    store.add("EBSolu9Q0Xo", None)

    def fake_fetch(handle: str, cid: str | None = None, timeout: float = 8.0):
        if handle == "@K3ymaN":
            return VideoInfo("EBSolu9Q0Xo", "Old Keyman", "https://www.youtube.com/watch?v=EBSolu9Q0Xo")
        return VideoInfo("RzkvtWdC6XM", "Old GirlK1d", "https://www.youtube.com/watch?v=RzkvtWdC6XM")

    processed = []
    monkeypatch.setattr("keyman_sniper.cli.fetch_latest_video", fake_fetch)
    monkeypatch.setattr("keyman_sniper.cli.process_video", lambda url, *a, **k: processed.append(url))

    s = Settings(
        **{
            **_settings(tmp_path).__dict__,
            "channels": (
                ChannelConfig("@K3ymaN", "UCXjG17d8H0MR-X2OfFZiMDA"),
                ChannelConfig("@GirlK1d", "UCsAr97wKeaFJN_7LtbBeKtw"),
            ),
        }
    )
    watch_step(s, store, seed_if_empty=True)
    assert processed == []
    assert store.has("RzkvtWdC6XM")
    assert store.has_channel("@GirlK1d")
