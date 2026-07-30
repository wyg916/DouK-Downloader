#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
抖音 Cookie 自动提取工具
使用 Playwright 打开抖音网页，提取登录态或访客 Cookie，
并写入 cookies.txt，供 DouK-Downloader 自动读取。
"""

import asyncio
import os
import sys
import time
from pathlib import Path
from typing import Dict

import yaml

try:
    from playwright.async_api import async_playwright, Page
    from rich.console import Console
    from rich.panel import Panel
    from rich.prompt import Confirm, Prompt
except ImportError:
    print("请先安装依赖: pip install playwright rich pyyaml")
    print("并执行: playwright install chromium")
    sys.exit(1)


console = Console()


def find_local_chromium() -> str | None:
    """返回可供 Playwright 启动的本机 Chromium 浏览器路径。"""
    program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    candidates = (
        Path(program_files) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(program_files_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(program_files) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(program_files_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    )
    for browser_path in candidates:
        if browser_path.is_file():
            # Playwright 的 Windows 调用链要求这里是 str，而非 WindowsPath。
            return str(browser_path)
    return None


class CookieExtractor:
    """Cookie 提取器"""

    def __init__(self, config_path: str = "config_simple.yml") -> None:
        self.config_path = config_path
        self.cookies: Dict[str, str] = {}

    async def extract_cookies(self, headless: bool = False) -> Dict[str, str]:
        """提取 Cookie（支持未登录访客 Cookie）"""
        console.print(
            Panel.fit(
                "[bold cyan]抖音Cookie自动提取器[/bold cyan]\n"
                "[dim]将自动打开浏览器，请在浏览器中完成登录；如果不登录，也会尽量提取访客Cookie[/dim]",
                border_style="cyan",
            )
        )

        async with async_playwright() as p:
            launch_options = {
                "headless": headless,
                "args": ["--disable-blink-features=AutomationControlled"],
            }
            if browser_path := find_local_chromium():
                launch_options["executable_path"] = browser_path
                console.print(f"[dim]使用本机浏览器: {browser_path}[/dim]")
            browser = await p.chromium.launch(**launch_options)

            context = await browser.new_context(
                viewport={"width": 1280, "height": 720},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            )

            await context.add_init_script(
                """
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });
                """
            )

            page = await context.new_page()

            try:
                console.print("\n[cyan]正在打开抖音首页...[/cyan]")
                try:
                    # 放宽超时时间，并避免等待 networkidle（抖音长连接较多）
                    await page.goto(
                        "https://www.douyin.com",
                        wait_until="load",
                        timeout=120_000,
                    )
                except Exception as e:  # noqa: BLE001
                    console.print(
                        f"\n[yellow]访问抖音首页超时或失败: {e}[/yellow]"
                    )
                    console.print(
                        "[yellow]请检查网络，或在已打开的浏览器中手动访问 https://www.douyin.com[/yellow]"
                    )

                console.print("\n[yellow]请在浏览器中完成登录操作（可选）[/yellow]")
                console.print("[dim]登录方式：[/dim]")
                console.print("  1. 扫码登录（推荐）")
                console.print("  2. 手机号登录")
                console.print("  3. 第三方账号登录")

                # 最长等待 180 秒登录；若未登录也继续提取访客 Cookie
                logged_in = await self._wait_for_login(page, timeout=120)

                if logged_in:
                    console.print(
                        "\n[green]✓ 检测到已登录，将提取登录态 Cookie...[/green]"
                    )
                else:
                    console.print(
                        "\n[yellow]未检测到登录状态，将尝试提取访客 Cookie（功能可能受限）[/yellow]"
                    )

                # 不论是否登录，都尝试提取 Cookie
                cookies = await context.cookies()

                cookie_dict: Dict[str, str] = {}
                cookie_string_parts = []
                for cookie in cookies:
                    name = cookie.get("name")
                    value = cookie.get("value")
                    if not name or value is None:
                        continue
                    cookie_dict[name] = value
                    cookie_string_parts.append(f"{name}={value}")

                if not cookie_dict:
                    console.print("\n[red]✗ 未能提取到任何 Cookie[/red]")
                    return {}

                cookie_string = "; ".join(cookie_string_parts)
                self.cookies = cookie_dict

                # 显示关键 Cookie（包括未登录场景）
                console.print("\n[cyan]提取到的关键 Cookie（如存在）：[/cyan]")
                important_cookies = [
                    "sessionid",
                    "sessionid_ss",
                    "ttwid",
                    "passport_csrf_token",
                    "msToken",
                ]
                for name in important_cookies:
                    if name in cookie_dict:
                        value = cookie_dict[name]
                        short = f"{value[:20]}..." if len(value) > 20 else value
                        console.print(f"  • {name}: {short}")

                # 保存到配置文件，便于独立使用
                self._save_cookies(cookie_dict)
                console.print("[green]✓ Cookie 已保存到配置文件[/green]")

                # 保存完整 Cookie 串到 cookies.txt，供 DouK-Downloader 读取
                with open("cookies.txt", "w", encoding="utf-8") as f:
                    f.write(cookie_string.strip())
                console.print(
                    "[green]✓ 完整 Cookie 已保存到 cookies.txt[/green]"
                )

                return cookie_dict

            except Exception as e:  # noqa: BLE001
                console.print(f"\n[red]✗ 提取 Cookie 失败: {e}[/red]")
                return {}
            finally:
                await browser.close()

    async def _wait_for_login(self, page: Page, timeout: int = 300) -> bool:
        """等待用户登录；若超时则返回 False

        综合通过页面元素、URL 以及 Cookie 判断登录状态，一旦检测到已登录就立刻结束等待。
        """
        start_time = time.time()

        while time.time() - start_time < timeout:
            try:
                # 方式 1：检查是否出现头像元素
                avatar = await page.query_selector('div[class*="avatar"]')
                if avatar:
                    await asyncio.sleep(2)
                    return True

                # 方式 2：URL 是否包含 /user/
                current_url = page.url
                if "/user/" in current_url:
                    await asyncio.sleep(2)
                    return True

                # 方式 3：检查登录后菜单元素
                user_menu = await page.query_selector('[class*="user-info"]')
                if user_menu:
                    await asyncio.sleep(2)
                    return True

                # 方式 4：检查 Cookie 中是否已经存在登录态（sessionid / sessionid_ss）
                try:
                    context = page.context
                    cookies = await context.cookies()
                    for cookie in cookies:
                        domain = cookie.get("domain") or ""
                        name = cookie.get("name") or ""
                        value = cookie.get("value")
                        if (
                            "douyin.com" in domain
                            and name in {"sessionid", "sessionid_ss"}
                            and value
                        ):
                            console.print(
                                "\n[green]✓ 检测到登录 Cookie，立即继续后续步骤。[/green]"
                            )
                            await asyncio.sleep(1)
                            return True
                except Exception:  # noqa: BLE001
                    # 读取 Cookie 失败不影响其它检测方式
                    pass
            except Exception:  # noqa: BLE001
                # 页面可能还在跳转，忽略本轮错误，继续等待
                pass

            await asyncio.sleep(2)
            elapsed = int(time.time() - start_time)
            remaining = timeout - elapsed
            if remaining < 0:
                remaining = 0
            console.print(
                f"\r[dim]等待登录中... ({remaining} 秒后超时)[/dim]", end=""
            )

        return False

    def _save_cookies(self, cookies: Dict[str, str]) -> None:
        """保存 Cookie 到本地配置文件（config_simple.yml）"""
        if os.path.exists(self.config_path):
            with open(self.config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f) or {}
        else:
            config = {}

        config["cookies"] = cookies

        with open(self.config_path, "w", encoding="utf-8") as f:
            yaml.dump(config, f, allow_unicode=True, default_flow_style=False)

    async def quick_extract(self) -> Dict[str, str]:
        """从已登录浏览器（调试模式）快速提取 Cookie"""
        console.print("\n[cyan]尝试从已打开的浏览器提取 Cookie...[/cyan]")
        console.print("[dim]请确保您已在浏览器中登录抖音[/dim]")

        console.print("\n[yellow]请按以下步骤操作：[/yellow]")
        console.print("1. 关闭所有 Chrome 浏览器实例")
        console.print(
            "2. 使用调试模式启动 Chrome：chrome.exe --remote-debugging-port=9222"
        )
        console.print("3. 在打开的浏览器中访问并登录 https://www.douyin.com")
        console.print("4. 完成后返回此窗口并按 Enter 继续...")
        input()

        from playwright.async_api import async_playwright as _async_playwright

        try:
            async with _async_playwright() as p:
                browser = await p.chromium.connect_over_cdp(
                    "http://localhost:9222"
                )
                contexts = browser.contexts

                if not contexts:
                    console.print("[red]未找到浏览器上下文[/red]")
                    return {}

                context = contexts[0]
                cookies = await context.cookies()
                cookie_dict: Dict[str, str] = {}

                for cookie in cookies:
                    domain = cookie.get("domain") or ""
                    if "douyin.com" in domain:
                        name = cookie.get("name")
                        value = cookie.get("value")
                        if name and value is not None:
                            cookie_dict[name] = value

                if cookie_dict:
                    console.print("[green]✓ 成功提取 Cookie[/green]")
                    self._save_cookies(cookie_dict)

                    cookie_string = "; ".join(
                        f"{k}={v}" for k, v in cookie_dict.items()
                    )
                    with open("cookies.txt", "w", encoding="utf-8") as f:
                        f.write(cookie_string.strip())
                    console.print(
                        "[green]✓ 完整 Cookie 已保存到 cookies.txt[/green]"
                    )
                    return cookie_dict

                console.print("[red]未找到抖音相关 Cookie[/red]")
                return {}

        except Exception as e:  # noqa: BLE001
            console.print(f"[red]连接浏览器失败: {e}[/red]")
            console.print("[yellow]请确认浏览器确实以调试模式启动[/yellow]")
            return {}


async def main() -> None:
    """命令行入口"""
    extractor = CookieExtractor()

    if "--auto" in sys.argv:
        cookies = await extractor.extract_cookies(headless=False)
        if cookies:
            console.print("\n[green]✓ Cookie 提取完成[/green]")
        else:
            console.print("\n[red]✗ 未能提取 Cookie[/red]")
        return

    console.print("\n[cyan]请选择提取方式：[/cyan]")
    console.print("1. 自动登录提取（推荐）")
    console.print("2. 从已登录浏览器提取")
    console.print("3. 手动输入Cookie")

    choice = Prompt.ask("请选择", choices=["1", "2", "3"], default="1")

    if choice == "1":
        # 自动登录提取
        headless = not Confirm.ask("是否显示浏览器界面？", default=True)
        cookies = await extractor.extract_cookies(headless=headless)
    elif choice == "2":
        # 从已登录浏览器提取
        cookies = await extractor.quick_extract()
    else:
        # 手动输入
        console.print("\n[cyan]请输入 Cookie 字符串：[/cyan]")
        console.print("[dim]格式: name1=value1; name2=value2; ...[/dim]")
        cookie_string = Prompt.ask("Cookie")

        cookies: Dict[str, str] = {}
        for item in cookie_string.split(";"):
            if "=" in item:
                key, value = item.strip().split("=", 1)
                cookies[key] = value

        if cookies:
            extractor._save_cookies(cookies)
            with open("cookies.txt", "w", encoding="utf-8") as f:
                f.write("; ".join(f"{k}={v}" for k, v in cookies.items()))
            console.print("[green]✓ Cookie 已保存[/green]")

    if cookies:
        console.print("\n[green]✓ Cookie 提取完成！[/green]")
        console.print("[dim]您现在可以返回 DouK-Downloader 继续操作。[/dim]")
    else:
        console.print("\n[red]✗ 未能提取 Cookie[/red]")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]用户取消操作[/yellow]")
    except Exception as e:  # noqa: BLE001
        console.print(f"\n[red]程序异常: {e}[/red]")
