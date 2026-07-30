from re import compile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..tools import ColorfulConsole
    from .database import Database

__all__ = [
    "DownloadRecorder",
]


class DownloadRecorder:
    """
    基于数据库的作品下载记录管理器。

    - 记录已下载作品的 ID，避免重复下载；
    - 提供按单个 ID 或批量 ID 删除的能力；
    - 当开关为 False 时，不进行任何记录操作。
    """

    detail = compile(r"\d{19}")

    def __init__(self, database: "Database", switch: bool, console: "ColorfulConsole"):
        self.switch = bool(switch)
        self.console = console
        self.database = database

    async def has_id(self, id_: str) -> bool:
        return (
            await self.database.has_download_data(id_) if self.switch and id_ else False
        )

    async def update_id(self, id_: str) -> None:
        if self.switch and id_:
            await self.database.write_download_data(id_)

    async def delete_id(self, id_: str) -> None:
        if self.switch and id_:
            await self.database.delete_download_data(id_)

    async def delete_ids(self, ids: str) -> None:
        if ids.upper() == "ALL":
            await self.database.delete_all_download_data()
        else:
            ids_list = self.__extract_ids(ids)
            await self.database.delete_download_data(ids_list)

    def __extract_ids(self, ids: str) -> list[str]:
        result: list[str] = []
        for token in ids.split():
            if match := self.detail.search(token):
                result.append(match.group())
        return result
