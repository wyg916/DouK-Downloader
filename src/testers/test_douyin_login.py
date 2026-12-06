import asyncio
from importlib import import_module
from types import SimpleNamespace

import pytest

import cookie_extractor as login
from src.application import TikTokDownloader
from src.config import Settings
from src.interface.douyin_session import SessionCheck, SessionState, check_self_profile
from src.tools import ColorfulConsole


def configured(tmp_path):
    settings = Settings(tmp_path, ColorfulConsole(debug=False))
    settings.update(
        Settings.default | {"cookie": {"fixture": "old"}, "root": "old-destination"}
    )
    return settings


class BrowserPage:
    def __init__(self):
        self.open = True
        self.context = SimpleNamespace(cookies=self.cookies)

    def is_closed(self):
        return not self.open

    async def cookies(self, url):
        assert url == login.SELF_PROFILE
        return [{"name": "fixture", "value": "new"}]


@pytest.mark.parametrize(
    "status,payload,state",
    [
        (200, {"status_code": 8, "user": {"uid": "0"}}, SessionState.GUEST),
        (200, {"status_code": 0, "user": {"uid": "123"}}, SessionState.VERIFIED),
        (200, {"status_code": 0, "user": {"uid": "0"}}, SessionState.UNKNOWN),
        (200, {"status_code": 0, "user": {"nickname": "guest"}}, SessionState.UNKNOWN),
        (403, None, SessionState.UNKNOWN),
        (401, None, SessionState.GUEST),
    ],
)
def test_self_profile_requires_a_server_verified_identity(status, payload, state):
    assert check_self_profile(status, payload).state is state


def test_pending_rechecks_keep_the_same_page_and_require_both_identities(
    tmp_path, monkeypatch
):
    settings = configured(tmp_path)
    old_bytes = settings.path.read_bytes()
    control = login.LoginControl()
    page = BrowserPage()
    own = SessionCheck(SessionState.VERIFIED, "123")
    browser_states = iter(
        (SessionCheck(SessionState.GUEST), SessionCheck(SessionState.UNKNOWN), own, own)
    )
    client_states = iter((SessionCheck(SessionState.VERIFIED, "999"), own))
    steps = []

    async def browser_check(context):
        assert context is page.context and page.open
        assert settings.path.read_bytes() == old_bytes
        return next(browser_states)

    async def client_check(candidate):
        assert candidate["cookie"] == {"fixture": "new"}
        assert settings.path.read_bytes() == old_bytes
        return next(client_states)

    def report(message):
        if message.startswith("正在核验"):
            return
        steps.append(message)
        control.check.set()

    monkeypatch.setattr(login, "browser_session", browser_check)
    monkeypatch.setattr(login, "verify_configured_session", client_check)
    assert asyncio.run(login.wait_for_login(page, control, settings, report)) is None
    assert page.open
    assert len(steps) == 4
    assert settings.read()["cookie"] == {"fixture": "new"}
    assert settings.read()["root"] == "old-destination"
    assert "fixture" not in " ".join(steps)


@pytest.mark.parametrize("close", [False, True])
def test_cancel_or_browser_close_preserves_old_settings(tmp_path, close):
    settings = configured(tmp_path)
    original = settings.path.read_bytes()
    control = login.LoginControl()
    page = BrowserPage()
    if close:
        page.open = False
    else:
        control.cancel.set()
    result = asyncio.run(login.wait_for_login(page, control, settings, lambda _: None))
    assert ("关闭" if close else "取消") in result
    assert settings.path.read_bytes() == original


def test_failed_atomic_replace_preserves_original(tmp_path, monkeypatch):
    settings = configured(tmp_path)
    original = settings.path.read_bytes()

    def fail(*args):
        raise PermissionError

    monkeypatch.setattr("src.config.settings.replace", fail)
    with pytest.raises(PermissionError):
        settings.update(settings.read() | {"cookie": {"fixture": "new"}})
    assert settings.path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [settings.path]


def test_cancellation_during_client_verification_discards_the_staged_file(
    tmp_path, monkeypatch
):
    settings = configured(tmp_path)
    original = settings.path.read_bytes()
    control = login.LoginControl()
    control.check.set()
    own = SessionCheck(SessionState.VERIFIED, "123")

    async def browser_check(_):
        return own

    async def client_check(candidate):
        assert candidate["cookie"] == {"fixture": "new"}
        control.cancel.set()
        return own

    monkeypatch.setattr(login, "browser_session", browser_check)
    monkeypatch.setattr(login, "verify_configured_session", client_check)
    result = asyncio.run(
        login.wait_for_login(BrowserPage(), control, settings, lambda _: None)
    )
    assert "取消" in result
    assert settings.path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [settings.path]


def test_desktop_task_loads_douyin_once_and_releases_resources(monkeypatch):
    module = import_module("src.application.TikTokDownloader")
    events = []
    original_settings = {"tiktok_platform": True}

    class Parameter:
        run_command = []

        def __init__(self, settings, cookie, **config):
            assert config["tiktok_platform"] is False
            self.CLEANER = SimpleNamespace(set_rule=lambda *_: None)

        def set_headers_cookie(self):
            events.append("session")

        async def update_params_offline(self):
            events.append("offline")

        async def close_client(self):
            events.append("client")

    class Database:
        async def __aexit__(self, *_):
            events.append("database")

    monkeypatch.setattr(module, "Parameter", Parameter)
    monkeypatch.setattr(
        module, "MigrateFolder", lambda _: SimpleNamespace(compatible=lambda: None)
    )
    monkeypatch.setattr(
        TikTokDownloader, "rename_compatible", staticmethod(lambda: None)
    )
    app = TikTokDownloader(desktop_task=True)
    app.settings = SimpleNamespace(read=lambda: original_settings)
    app.database = Database()
    app.restart_cycle_task = lambda *_: pytest.fail("desktop started a periodic thread")
    app.close = lambda: pytest.fail("desktop cleanup called the CLI shutdown path")

    async def run():
        await app.check_settings(restart=False)
        await app.__aexit__(None, None, None)

    asyncio.run(run())
    assert original_settings["tiktok_platform"]
    assert events == ["session", "offline", "client", "database"]
