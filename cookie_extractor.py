#!/usr/bin/env python
"""Open Douyin for manual sign-in and verify the session before saving it."""

import asyncio
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

from playwright.async_api import Error as PlaywrightError, async_playwright

from src.config import Settings
from src.custom import PROJECT_ROOT
from src.interface.douyin_session import (
    HOME,
    SELF_PARAMS,
    SELF_PROFILE,
    SessionCheck,
    SessionState,
    check_self_profile,
    verify_configured_session,
)
from src.tools import ColorfulConsole


def find_local_chromium() -> str | None:
    program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    candidates = (
        Path(program_files) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(program_files_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(program_files) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(program_files_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    )
    return next((str(path) for path in candidates if path.is_file()), None)


@dataclass
class LoginControl:
    check: Event = field(default_factory=Event)
    cancel: Event = field(default_factory=Event)
    focus: Event = field(default_factory=Event)
    closed: Event = field(default_factory=Event)
    verified_config: dict | None = field(default=None, repr=False)


async def browser_session(context) -> SessionCheck:
    try:
        response = await context.request.get(
            SELF_PROFILE,
            params=SELF_PARAMS,
            headers={"Referer": HOME},
            timeout=10_000,
            max_redirects=0,
        )
        try:
            payload = await response.json() if response.status == 200 else None
            return check_self_profile(response.status, payload)
        finally:
            await response.dispose()
    except (PlaywrightError, ValueError):
        return SessionCheck(SessionState.UNKNOWN)


async def wait_for_login(page, control, settings, report, *, reminder_seconds=120):
    def read_current():
        try:
            return settings.read_file(settings.path)
        except FileNotFoundError:
            return Settings.default.copy()

    previous_cookie = read_current().get("cookie")
    deadline = asyncio.get_running_loop().time() + reminder_seconds
    waiting = "等待你完成平台验证。完成后点击“我已完成，重新检查”。"
    report(waiting)
    while not control.cancel.is_set():
        if control.closed.is_set() or page.is_closed():
            return "浏览器已关闭，本次登录结束。"
        if control.focus.is_set():
            control.focus.clear()
            try:
                await page.bring_to_front()
            except PlaywrightError:
                if page.is_closed():
                    return "浏览器已关闭，本次登录结束。"
        if not control.check.is_set():
            if asyncio.get_running_loop().time() >= deadline:
                report("仍在等待平台验证。可以继续操作、重新检查或取消。")
                deadline += reminder_seconds
            await asyncio.sleep(0.2)
            continue

        control.check.clear()
        report("正在核验浏览器与下载器会话……")
        browser_result = await browser_session(page.context)
        if control.cancel.is_set() or control.closed.is_set() or page.is_closed():
            continue
        if browser_result.state is SessionState.GUEST:
            report(waiting)
            continue
        if browser_result.state is SessionState.UNKNOWN:
            report("浏览器会话暂时无法确认，可继续验证或重新检查。")
            continue

        try:
            cookies = {
                item["name"]: item["value"]
                for item in await page.context.cookies(SELF_PROFILE)
                if item["name"] and item["value"]
            }
        except PlaywrightError:
            report("暂时无法读取本次浏览器会话，可重新检查。")
            continue
        try:
            current = read_current()
            if current.get("cookie") != previous_cookie:
                return "配置中的会话已由其他操作更新，请重新发起登录。"
            with settings.stage(current | {"cookie": cookies}) as staged:
                candidate = settings.read_file(staged)
                client_result = await verify_configured_session(candidate)
                if (
                    control.cancel.is_set()
                    or control.closed.is_set()
                    or page.is_closed()
                ):
                    continue
                if client_result != browser_result:
                    report("下载器会话暂时无法确认，可继续验证或重新检查。")
                    continue
                if read_current() != current:
                    report("核验期间配置有变更，请重新检查。")
                    continue
                settings.publish(staged)
                control.verified_config = candidate
        except OSError:
            report("写入配置失败，原配置仍保留。可以重新检查并重试。")
            continue
        return None
    return "已取消登录。"


async def login_in_browser(settings, control, report) -> str | None:
    """Return None only when the same account was verified and atomically saved."""
    try:
        async with async_playwright() as playwright:
            options = {"headless": False}
            if path := find_local_chromium():
                options["executable_path"] = path
            browser = await playwright.chromium.launch(**options)
            try:
                browser.on("disconnected", lambda _: control.closed.set())
                context = await browser.new_context(no_viewport=True)
                page = await context.new_page()
                try:
                    await page.goto(HOME, wait_until="domcontentloaded", timeout=12_000)
                except PlaywrightError:
                    report("抖音首页暂时无法访问，可在已打开的浏览器重试。")
                return await wait_for_login(page, control, settings, report)
            finally:
                if browser.is_connected():
                    try:
                        await browser.close()
                    except PlaywrightError:
                        pass
    except (PlaywrightError, OSError):
        return "无法启动或访问登录浏览器，请检查浏览器与网络后重试。"


async def login_from_terminal(settings, report=print) -> bool:
    if not sys.stdin.isatty():
        report("请从交互终端或桌面界面启动抖音登录。")
        return False
    control = LoginControl()

    async def commands():
        report("完成平台验证后按回车重新检查，输入 q 取消。")
        if sys.platform == "win32":
            from msvcrt import getwch, kbhit

            def read_key():
                return getwch() if kbhit() else None
        else:
            from select import select

            def read_key():
                return (
                    sys.stdin.readline() if select([sys.stdin], [], [], 0)[0] else None
                )

        while not control.closed.is_set():
            command = read_key()
            if command in ("q", "Q", "", "q\n", "Q\n", "\x1b"):
                control.cancel.set()
                return
            if command in ("\r", "\n"):
                control.check.set()
            await asyncio.sleep(0.1)

    listener = asyncio.create_task(commands())
    try:
        result = await login_in_browser(settings, control, report)
    finally:
        control.closed.set()
        await listener
    report(result or "抖音浏览器与下载器会话已核验并保存。")
    return result is None


if __name__ == "__main__":
    settings = Settings(PROJECT_ROOT, ColorfulConsole(debug=False))
    raise SystemExit(0 if asyncio.run(login_from_terminal(settings)) else 1)
