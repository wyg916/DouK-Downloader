from __future__ import annotations

import re
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import urlsplit

__all__ = [
    "BilibiliDownloadError",
    "BilibiliDownloader",
]


class BilibiliDownloadError(RuntimeError):
    """哔哩哔哩下载失败。"""


class _YtDlpLogger:
    ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

    def __init__(self, log: Callable[[str], None]) -> None:
        self.log = log

    @classmethod
    def clean(cls, message: Any) -> str:
        return cls.ANSI_ESCAPE.sub("", str(message)).strip()

    def debug(self, message: str) -> None:
        message = self.clean(message)
        # yt-dlp 会把常规信息也发送到 debug；只保留有助于用户判断进度的内容。
        if (
            not message.startswith("[debug] ")
            and not (message.startswith("[download] ") and "%" in message)
        ):
            self.log(message)

    def info(self, message: str) -> None:
        if message := self.clean(message):
            self.log(message)

    def warning(self, message: str) -> None:
        if message := self.clean(message):
            self.log(f"警告：{message}")

    def error(self, message: str) -> None:
        if message := self.clean(message):
            self.log(f"错误：{message}")


class BilibiliDownloader:
    """使用 yt-dlp 下载单个哔哩哔哩视频并合并音视频流。"""

    QUALITY_FORMATS = {
        "最佳画质": "bestvideo+bestaudio/best",
        "1080P": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        "720P": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        "480P": "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
    }

    def __init__(
        self,
        root: str | Path,
        *,
        quality: str = "最佳画质",
        log: Callable[[str], None] | None = None,
    ) -> None:
        if quality not in self.QUALITY_FORMATS:
            raise ValueError(f"不支持的画质选项：{quality}")
        self.root = Path(root)
        self.quality = quality
        self.log = log or (lambda _message: None)
        self._last_percent = -10
        self._final_filepath = ""

    @staticmethod
    def _load_backend():
        try:
            import yt_dlp
            from yt_dlp.extractor.bilibili import BiliBiliIE
        except ImportError as exc:
            raise BilibiliDownloadError(
                "缺少 yt-dlp 依赖，请先执行 pip install -r requirements.txt。"
            ) from exc
        return yt_dlp, BiliBiliIE

    @staticmethod
    def _prefetch_webpage(url: str) -> tuple[str, str]:
        """用浏览器指纹请求页面，规避 B 站短链和页面的 412 风控。"""
        try:
            from curl_cffi import requests
        except ImportError as exc:
            raise BilibiliDownloadError(
                "缺少 curl-cffi 依赖，请先执行 pip install -r requirements.txt。"
            ) from exc
        try:
            response = requests.get(
                url,
                impersonate="chrome",
                timeout=30,
            )
            response.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            raise BilibiliDownloadError(f"哔哩哔哩页面解析失败：{exc}") from exc

        final_url = str(response.url)
        host = (urlsplit(final_url).hostname or "").lower()
        if not (host == "bilibili.com" or host.endswith(".bilibili.com")):
            raise BilibiliDownloadError(
                f"短链跳转到了不受支持的地址：{final_url}"
            )
        return final_url, response.text

    @staticmethod
    def _find_ffmpeg() -> str:
        if system_ffmpeg := shutil.which("ffmpeg"):
            return system_ffmpeg
        try:
            import imageio_ffmpeg
        except ImportError as exc:
            raise BilibiliDownloadError(
                "未检测到 FFmpeg。请安装 FFmpeg，或执行 "
                "pip install -r requirements.txt 安装内置后端。"
            ) from exc
        try:
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as exc:  # noqa: BLE001
            raise BilibiliDownloadError(f"无法加载 FFmpeg：{exc}") from exc

    def _progress_hook(self, data: dict[str, Any]) -> None:
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            downloaded = data.get("downloaded_bytes") or 0
            if total:
                percent = int(downloaded * 100 / total)
                bucket = percent // 10 * 10
                if bucket >= self._last_percent + 10:
                    self._last_percent = bucket
                    speed = _YtDlpLogger.clean(data.get("_speed_str", ""))
                    eta = _YtDlpLogger.clean(data.get("_eta_str", ""))
                    suffix = " ".join(
                        value
                        for value in (
                            f"速度 {speed}" if speed else "",
                            f"剩余 {eta}" if eta else "",
                        )
                        if value
                    )
                    self.log(
                        f"哔哩哔哩下载进度：{min(percent, 100)}%"
                        + (f"（{suffix}）" if suffix else "")
                    )
        elif status == "finished":
            filename = data.get("filename")
            if filename:
                self._final_filepath = str(filename)
            self.log("媒体流下载完成，正在合并音视频…")

    def _postprocessor_hook(self, data: dict[str, Any]) -> None:
        if data.get("status") != "finished":
            return
        info = data.get("info_dict") or {}
        filepath = info.get("filepath") or info.get("_filename")
        if filepath:
            self._final_filepath = str(filepath)

    @staticmethod
    def _result_filepath(info: dict[str, Any], prepared: str, captured: str) -> str:
        candidates = [
            captured,
            info.get("filepath"),
            info.get("_filename"),
            prepared,
        ]
        for value in candidates:
            if value and Path(value).is_file():
                return str(Path(value).resolve())

        prepared_path = Path(prepared)
        for extension in (".mp4", ".mkv", ".webm"):
            candidate = prepared_path.with_suffix(extension)
            if candidate.is_file():
                return str(candidate.resolve())
        return str(Path(captured or prepared).resolve())

    def download(self, url: str) -> dict[str, Any]:
        yt_dlp, bilibili_ie = self._load_backend()
        final_url, webpage = self._prefetch_webpage(url)
        ffmpeg = self._find_ffmpeg()
        destination = self.root.joinpath("Bilibili")
        destination.mkdir(parents=True, exist_ok=True)
        output_template = str(
            destination.joinpath("%(title).180B [%(id)s].%(ext)s")
        )
        options = {
            "format": self.QUALITY_FORMATS[self.quality],
            "format_sort": ["res", "vcodec:h264", "acodec:aac"],
            "merge_output_format": "mp4",
            "outtmpl": output_template,
            "noplaylist": True,
            "continuedl": True,
            # B 站部分 CDN 会在约 20-30 MiB 后主动断开长连接。
            # 分块 Range 请求能稳定续传，也便于失败时切换新连接。
            "http_chunk_size": 5 * 1024 * 1024,
            "retries": 8,
            "fragment_retries": 8,
            "file_access_retries": 3,
            "overwrites": False,
            "windowsfilenames": True,
            "ffmpeg_location": ffmpeg,
            "logger": _YtDlpLogger(self.log),
            "progress_hooks": [self._progress_hook],
            "postprocessor_hooks": [self._postprocessor_hook],
            "quiet": True,
            "noprogress": True,
            "no_color": True,
            "no_warnings": False,
        }

        self.log(f"开始解析哔哩哔哩视频（{self.quality}）…")
        try:
            prefetched_url = final_url
            prefetched_webpage = webpage

            class PrefetchedBilibiliIE(bilibili_ie):
                """复用预取页面，其余格式/API 解析继续交给 yt-dlp。"""

                def _download_webpage_handle(
                    self,
                    url_or_request,
                    *args,
                    **kwargs,
                ):
                    request_url = str(
                        getattr(url_or_request, "url", url_or_request)
                    )
                    parsed = urlsplit(request_url)
                    if (
                        parsed.hostname
                        and parsed.hostname.endswith("bilibili.com")
                        and "/video/" in parsed.path
                    ):
                        return prefetched_webpage, SimpleNamespace(url=prefetched_url)
                    return super()._download_webpage_handle(
                        url_or_request,
                        *args,
                        **kwargs,
                    )

            with yt_dlp.YoutubeDL(options) as ydl:
                extractor = PrefetchedBilibiliIE(ydl)
                ydl.add_info_extractor(extractor)
                info = ydl.extract_info(
                    final_url,
                    download=True,
                    ie_key=extractor.ie_key(),
                )
                if not isinstance(info, dict):
                    raise BilibiliDownloadError("未获取到有效的视频信息。")
                prepared = ydl.prepare_filename(info)
        except BilibiliDownloadError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise BilibiliDownloadError(f"哔哩哔哩视频下载失败：{exc}") from exc

        filepath = self._result_filepath(info, prepared, self._final_filepath)
        return {
            "platform": "bilibili",
            "id": str(info.get("id") or ""),
            "title": str(info.get("title") or ""),
            "uploader": str(info.get("uploader") or info.get("channel") or ""),
            "duration": info.get("duration"),
            "width": info.get("width"),
            "height": info.get("height"),
            "filepath": filepath,
        }
