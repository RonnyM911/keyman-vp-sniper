from pathlib import Path
from keyman_sniper.config import CODE_PATTERN, load_settings
from keyman_sniper.state import SeenStore


def test_load_settings_defaults_and_env(tmp_path: Path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-key\n"
        "TARGET_MODE=browser\n"
        "POLL_INTERVAL_SEC=7\n"
        "TELEGRAM_BOT_TOKEN=bot123\n"
        "TELEGRAM_CHAT_ID=456\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TARGET_MODE", raising=False)
    monkeypatch.delenv("POLL_INTERVAL_SEC", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    s = load_settings(env_file)
    assert s.channel_id == "UCXjG17d8H0MR-X2OfFZiMDA"
    assert s.gemini_api_key == "test-key"
    assert s.target_mode == "browser"
    assert s.poll_interval_sec == 7.0
    assert s.gemini_model == "gemini-3.5-flash-lite"
    assert s.telegram_bot_token == "bot123"
    assert s.telegram_chat_id == "456"


def test_code_pattern_matches_ra_codes():
    match = CODE_PATTERN.search("code: RA-7VHMCLPEQ58GC3YG here")
    assert match is not None
    assert match.group(1) == "RA-7VHMCLPEQ58GC3YG"
    assert CODE_PATTERN.search("200VP") is None


def test_seen_store_persists_videos_and_coords(tmp_path: Path):
    store = SeenStore(tmp_path / "state.json")
    assert not store.has("abc")
    store.add("abc", "RA-1234567890ABCD")
    store.save_coords(640, 480)
    reloaded = SeenStore(tmp_path / "state.json")
    assert reloaded.has("abc")
    assert reloaded.load_coords() == (640, 480)


def test_load_settings_parses_default_and_custom_channels(tmp_path: Path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("CHANNELS=@ChanA=UC111,@ChanB\n", encoding="utf-8")
    monkeypatch.delenv("CHANNELS", raising=False)
    custom = load_settings(env_file)
    assert [(c.handle, c.channel_id) for c in custom.channels] == [("@ChanA", "UC111"), ("@ChanB", None)]

    default_env = tmp_path / ".env.default"
    default_env.write_text("", encoding="utf-8")
    monkeypatch.delenv("CHANNELS", raising=False)
    defaults = load_settings(default_env)
    handles = [c.handle for c in defaults.channels]
    assert "@K3ymaN" in handles
    assert "@GirlK1d" in handles


def test_seen_store_tracks_seeded_channels(tmp_path: Path):
    store = SeenStore(tmp_path / "state.json")
    assert not store.has_channel("@GirlK1d")
    store.mark_channel("@GirlK1d", "RzkvtWdC6XM")
    reloaded = SeenStore(tmp_path / "state.json")
    assert reloaded.has_channel("@GirlK1d")
    assert reloaded.has("RzkvtWdC6XM")
