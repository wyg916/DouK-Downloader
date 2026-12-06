import asyncio
import csv
import struct
import subprocess
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from types import SimpleNamespace

import httpx
import imageio_ffmpeg

from gui_main import DouKGuiApp
from src.downloader.download import DownloadOutcome, Downloader
from src.gui_edition.account_batch import AccountPreview, BatchSelection, collect_works
from src.manager.recorder import DownloadRecorder
from src.record import BaseLogger
from src.storage.manager import RecordManager
from src.tools import Cleaner, ColorfulConsole


def png(color):
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\0" + color))
        + chunk(b"IEND", b"")
    )


def test_preview_queue_and_saved_media_are_the_same_work_ids(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    fixture_video = source / "fixture.mp4"
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:size=16x16:rate=4",
            "-t",
            "0.5",
            "-c:v",
            "mpeg4",
            str(fixture_video),
        ],
        check=True,
        capture_output=True,
    )
    video = fixture_video.read_bytes()
    image_1 = png(b"\xff\x00\x00")
    image_2 = png(b"\x00\xff\x00")
    cover = png(b"\x00\x00\xff")
    payloads = {
        "/video": (200, "video/mp4", video),
        "/album-1": (200, "image/png", image_1),
        "/album-2": (200, "image/png", image_2),
        "/cover": (200, "image/png", cover),
        "/invalid": (200, "text/html", b"<html>challenge</html>"),
        "/unavailable": (503, "text/plain", b"unavailable"),
    }
    requests = []

    class SampleHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            status, content_type, body = payloads[self.path]
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), SampleHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = f"http://127.0.0.1:{server.server_port}"

    def work(work_id, media, links, cover_url=""):
        return {
            "aweme_id": work_id,
            "id": work_id,
            "type": media,
            "nickname": "Sample",
            "desc": "Same title",
            "downloads": links,
            "static_cover": cover_url,
            "dynamic_cover": "",
            "music_url": "",
        }

    raw = [
        work("10001", "视频", host + "/video", host + "/cover"),
        work("10002", "图集", [host + "/album-1", host + "/album-2"]),
        work("10003", "视频", host + "/video"),
        work("10004", "图集", [host + "/album-1", host + "/unavailable"]),
        work("10005", "视频", host + "/invalid"),
        work("10006", "视频", host + "/video"),
    ]

    async def request_page(cursor):
        assert cursor == 0
        return {"status_code": 0, "aweme_list": raw, "has_more": 1, "max_cursor": 1}

    async def normalize(page):
        return page

    async def run_sample():
        account = await collect_works(
            AccountPreview("9988", "Sample"),
            request_page,
            normalize,
            BatchSelection(5, frozenset({"图集", "视频"}), True),
            Event(),
        )
        download_root = tmp_path / "downloads"
        download_root.mkdir()
        cache = tmp_path / "cache"
        cache.mkdir()
        console = ColorfulConsole(debug=False)
        async with httpx.AsyncClient(trust_env=False) as client:
            parameter = SimpleNamespace(
                CLEANER=Cleaner(),
                client=client,
                client_tiktok=client,
                headers_download={},
                headers_download_tiktok={},
                logger=BaseLogger(tmp_path, console),
                xb=None,
                console=console,
                root=download_root,
                folder_name="Download",
                name_format=["nickname"],
                desc_length=64,
                name_length=64,
                split="_",
                folder_mode=False,
                music=False,
                dynamic_cover=False,
                static_cover=True,
                proxy=None,
                proxy_tiktok=None,
                download=True,
                max_size=0,
                chunk=512,
                max_retry=0,
                recorder=DownloadRecorder(None, False, console),
                timeout=5,
                ffmpeg=None,
                cache=cache,
                truncate=40,
                storage_format="csv",
            )
            downloader = Downloader(parameter, server_mode=True)
            target = downloader.storage_folder("post", account.uid, account.name)
            skip_file = target / "Sample_10003.mp4"
            skip_file.write_bytes(video)
            result = await downloader.run(
                account.works,
                "batch",
                False,
                mode="post",
                user_id=account.uid,
                user_name=account.name,
                identify_works=True,
            )
            await DouKGuiApp._export_batch_results(
                SimpleNamespace(record=RecordManager(), console=console),
                parameter,
                account,
            )
            return account, result, target

    try:
        account, result, target = asyncio.run(run_sample())
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    assert [work["id"] for work in account.works] == list(result)
    assert result == {
        "10001": DownloadOutcome.SAVED,
        "10002": DownloadOutcome.SAVED,
        "10003": DownloadOutcome.SKIPPED,
        "10004": DownloadOutcome.FAILED,
        "10005": DownloadOutcome.FAILED,
    }
    assert {file.name for file in target.iterdir()} == {
        "Sample_10001.mp4",
        "Sample_10001.png",
        "Sample_10002_1.png",
        "Sample_10002_2.png",
        "Sample_10003.mp4",
        "Sample_10004_1.png",
    }
    assert (
        (target / "Sample_10001.mp4").read_bytes()
        == (target / "Sample_10003.mp4").read_bytes()
        == video
    )
    assert (target / "Sample_10001.png").read_bytes() == cover
    assert (target / "Sample_10002_1.png").read_bytes() == image_1
    assert (target / "Sample_10002_2.png").read_bytes() == image_2
    assert requests.count("/video") == 1
    export = next((target.parent / "Data").glob("*.csv"))
    with export.open(encoding="utf-8-sig", newline="") as stream:
        exported = list(csv.reader(stream))[1:]
    assert len(exported) == 5
    assert all(work_id in " ".join(row) for work_id, row in zip(result, exported))
