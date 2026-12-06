import asyncio
from pathlib import Path

from src.downloader.download import Downloader


class _Recorder:
    def __init__(self, ids: set[str] | None = None) -> None:
        self.ids = ids or set()
        self.deleted: list[str] = []

    async def has_id(self, id_: str) -> bool:
        return id_ in self.ids

    async def delete_id(self, id_: str) -> None:
        self.deleted.append(id_)
        self.ids.discard(id_)


class _Log:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def info(self, message: str, *args) -> None:
        self.messages.append(message)

    def warning(self, message: str, *args) -> None:
        self.messages.append(message)

    def error(self, message: str, *args) -> None:
        self.messages.append(message)


def _downloader(ids: set[str] | None = None) -> tuple[Downloader, _Recorder]:
    downloader = Downloader.__new__(Downloader)
    recorder = _Recorder(ids)
    downloader.recorder = recorder
    downloader.log = _Log()
    return downloader, recorder


def test_video_stale_record_is_removed_and_download_is_queued(tmp_path: Path) -> None:
    downloader, recorder = _downloader({"video-id"})
    tasks: list[tuple] = []

    asyncio.run(
        downloader.download_video(
            tasks,
            "sample",
            "video-id",
            {"downloads": "https://example.invalid/video"},
            set(),
            tmp_path.joinpath("cache"),
            tmp_path.joinpath("sample"),
        )
    )

    assert recorder.deleted == ["video-id"]
    assert len(tasks) == 1
    assert tasks[0][6] == "video-id"


def test_compatibility_skip_check_does_not_trust_only_the_record(
    tmp_path: Path,
) -> None:
    downloader, _ = _downloader({"video-id"})

    assert not asyncio.run(
        downloader.is_skip("video-id", tmp_path.joinpath("gone.mp4"))
    )


def test_complete_video_is_skipped_even_without_a_record(tmp_path: Path) -> None:
    downloader, recorder = _downloader()
    actual = tmp_path.joinpath("sample.mp4")
    actual.write_bytes(b"complete media")
    tasks: list[tuple] = []
    skipped: set[str] = set()

    asyncio.run(
        downloader.download_video(
            tasks,
            "sample",
            "video-id",
            {"downloads": "https://example.invalid/video"},
            skipped,
            tmp_path.joinpath("cache"),
            tmp_path.joinpath("sample"),
        )
    )

    assert not recorder.deleted
    assert not tasks
    assert skipped == {"video-id"}


def test_partial_album_queues_only_missing_files_and_ignores_record(
    tmp_path: Path,
) -> None:
    downloader, recorder = _downloader({"album-id"})
    tmp_path.joinpath("album_1.jpeg").write_bytes(b"first image")
    tasks: list[tuple] = []
    skipped: set[str] = set()
    item = {"downloads": ["first", "second", "third"]}

    asyncio.run(
        downloader.download_image(
            tasks,
            "album",
            "album-id",
            item,
            skipped,
            tmp_path.joinpath("cache"),
            tmp_path.joinpath("album"),
        )
    )

    assert recorder.deleted == ["album-id"]
    assert len(tasks) == 2
    assert all(task[6] is None for task in tasks)
    assert not skipped


def test_empty_target_is_removed_before_media_is_requeued(tmp_path: Path) -> None:
    downloader, _ = _downloader()
    empty = tmp_path.joinpath("sample.mp4")
    empty.touch()
    tasks: list[tuple] = []

    asyncio.run(
        downloader.download_video(
            tasks,
            "sample",
            "video-id",
            {"downloads": "https://example.invalid/video"},
            set(),
            tmp_path.joinpath("cache"),
            tmp_path.joinpath("sample"),
        )
    )

    assert len(tasks) == 1
    assert not empty.exists()
