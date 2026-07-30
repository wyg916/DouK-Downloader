from io import StringIO
from pathlib import Path

from gui_main import DouKGuiApp
from src.downloader import BilibiliDownloader
from src.downloader.bilibili import _YtDlpLogger
from src.tools import GuiConsole


def test_extract_urls_from_share_text() -> None:
    text = (
        "4.12 复制打开抖音，看看作品 "
        "https://v.douyin.com/1tcv5tYjxG8/ :2pm\n"
        "【视频-哔哩哔哩】 https://b23.tv/YguVenP。"
    )

    assert DouKGuiApp._extract_urls(text) == [
        "https://v.douyin.com/1tcv5tYjxG8/",
        "https://b23.tv/YguVenP",
    ]


def test_classify_supported_media_urls() -> None:
    assert (
        DouKGuiApp._classify_media_url("https://v.douyin.com/example/")
        == "douyin"
    )
    assert (
        DouKGuiApp._classify_media_url("https://www.douyin.com/video/123")
        == "douyin"
    )
    assert DouKGuiApp._classify_media_url("https://b23.tv/example") == "bilibili"
    assert (
        DouKGuiApp._classify_media_url("https://www.bilibili.com/video/BV1xx")
        == "bilibili"
    )
    assert DouKGuiApp._classify_media_url("https://example.com/video") is None


def test_douyin_existing_file_check_uses_current_directory(tmp_path: Path) -> None:
    name = "2026-06-15-视频-橙光Lab-codex"

    assert not DouKGuiApp._douyin_main_file_exists(tmp_path, name, "视频")

    video = tmp_path.joinpath(f"{name}.mp4")
    video.write_bytes(b"video")

    assert DouKGuiApp._douyin_main_file_exists(tmp_path, name, "视频")
    assert not DouKGuiApp._douyin_main_file_exists(tmp_path, "其他作品", "视频")


def test_douyin_image_dedup_accepts_numbered_files(tmp_path: Path) -> None:
    name = "2026-06-15-图集-橙光Lab"
    tmp_path.joinpath(f"{name}_1.jpeg").write_bytes(b"image")

    assert DouKGuiApp._douyin_main_file_exists(tmp_path, name, "图集")
    assert not DouKGuiApp._douyin_main_file_exists(tmp_path, name, "实况")


def test_bilibili_result_prefers_existing_merged_file(tmp_path: Path) -> None:
    prepared = tmp_path.joinpath("example.webm")
    merged = prepared.with_suffix(".mp4")
    merged.write_bytes(b"media")

    result = BilibiliDownloader._result_filepath({}, str(prepared), "")

    assert result == str(merged.resolve())


def test_bilibili_progress_removes_terminal_colors(tmp_path: Path) -> None:
    messages: list[str] = []
    downloader = BilibiliDownloader(tmp_path, log=messages.append)

    downloader._progress_hook(
        {
            "status": "downloading",
            "total_bytes": 100,
            "downloaded_bytes": 50,
            "_speed_str": "\x1b[0;32m10 MiB/s\x1b[0m",
            "_eta_str": "\x1b[0;33m00:02\x1b[0m",
        }
    )

    assert messages == ["哔哩哔哩下载进度：50%（速度 10 MiB/s 剩余 00:02）"]


def test_gui_console_does_not_log_rich_newline_repr() -> None:
    class NewLine:
        pass

    messages: list[str] = []
    console = GuiConsole(gui_log=messages.append, file=StringIO())

    console.print(NewLine())

    assert messages == []
    assert _YtDlpLogger.clean("\x1b[31mERROR\x1b[0m") == "ERROR"
