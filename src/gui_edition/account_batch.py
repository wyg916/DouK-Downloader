"""Homepage preview selection and pagination, shared by the GUI and its tests."""

from dataclasses import dataclass, field
from enum import Enum
from threading import Event

from src.interface.account import Account
from src.interface.douyin_session import LOGIN_REQUIRED
from src.interface.user import User
from src.storage.text import BaseTextLogger
from src.translation import _


class StopReason(Enum):
    END = "所选范围已全部取完"
    LIMIT = "达到采集上限"
    LOGIN = "登录状态失效或平台要求登录，未取完"
    NETWORK = "网络异常或请求失败，未取完"
    INVALID = "平台未返回可靠的分页结果，未取完"
    UNCONFIRMED_ACCOUNT = "无法确认此链接对应有效抖音账号，请核对主页链接"
    WORKS_UNAVAILABLE = "账号存在，平台未返回可见作品，未取完"
    REPEATED = "分页重复或游标未推进，未取完"
    CANCELLED = "已取消，未取完"


@dataclass(frozen=True)
class BatchSelection:
    limit: int | None
    media_types: frozenset[str]
    cover: bool

    def matches(self, work):
        return (
            any(work.get("type") == _(kind) for kind in self.media_types)
            if self.media_types
            else (self.cover and bool(work.get("static_cover")))
        )


@dataclass
class AccountPreview:
    uid: str
    name: str = ""
    works: list[dict] = field(default_factory=list)
    stop: StopReason = StopReason.INVALID
    total: int | None = None

    @property
    def summary(self):
        return f"已取 {len(self.works)} 条，{self.stop.value}"


def parse_limit(choice: str, custom: str) -> int | None:
    if choice == "全部":
        return None
    value = {"前 50 条": "50", "前 100 条": "100", "自定义": custom.strip()}[choice]
    if not value.isascii() or not value.isdecimal() or not (limit := int(value)):
        raise ValueError("自定义采集范围必须是大于 0 的整数。")
    return limit


async def collect_works(account, request_page, normalize, selection, cancelled: Event):
    cursor = 0
    cursors = {str(cursor)}
    seen_ids = set()
    seen_pages = set()
    while not cancelled.is_set():
        try:
            response = await request_page(cursor)
        except Exception:
            account.stop = (
                StopReason.CANCELLED if cancelled.is_set() else StopReason.NETWORK
            )
            return account
        if cancelled.is_set():
            break
        if not isinstance(response, dict) or not response:
            account.stop = StopReason.NETWORK
            return account
        code = response.get("status_code")
        raw = response.get("aweme_list")
        more = response.get("has_more")
        if (type(code) is int and code in LOGIN_REQUIRED) or (
            code == 0 and "aweme_list" not in response
        ):
            account.stop = StopReason.LOGIN
            return account
        if code != 0 or not isinstance(raw, list) or more not in (0, 1):
            account.stop = StopReason.INVALID
            return account
        if raw and any(
            not isinstance(item, dict) or not item.get("aweme_id") for item in raw
        ):
            account.stop = StopReason.INVALID
            return account
        page_ids = frozenset(str(item["aweme_id"]) for item in raw)
        if page_ids in seen_pages and (page_ids or more):
            account.stop = StopReason.REPEATED
            return account
        seen_pages.add(page_ids)
        try:
            normalized = await normalize(raw) if raw else ()
        except Exception:
            account.stop = (
                StopReason.CANCELLED if cancelled.is_set() else StopReason.INVALID
            )
            return account
        matching = []
        for work in normalized:
            work_id = str(work.get("id") or "")
            if work_id and work_id not in seen_ids and selection.matches(work):
                seen_ids.add(work_id)
                matching.append(work)
        if selection.limit is not None:
            remaining = selection.limit - len(account.works)
            account.works.extend(matching[:remaining])
            if len(matching) > remaining or (
                more and len(account.works) == selection.limit
            ):
                account.stop = StopReason.LIMIT
                return account
        else:
            account.works.extend(matching)
        if not more:
            account.stop = StopReason.END
            return account
        cursor = response.get("max_cursor")
        if type(cursor) not in (int, str) or not str(cursor).strip():
            account.stop = StopReason.INVALID
            return account
        if str(cursor) in cursors:
            account.stop = StopReason.REPEATED
            return account
        cursors.add(str(cursor))
    account.stop = StopReason.CANCELLED
    return account


async def preview_homepage(cli, url, selection, cancelled):
    sec_user_id = await cli.check_sec_user_id(url)
    if not sec_user_id:
        raise ValueError("无法从主页链接中提取账号。")
    api = Account(cli.parameter, sec_user_id=sec_user_id)
    account = AccountPreview(sec_user_id)
    saw_posts = False

    async def normalize(raw):
        nonlocal saw_posts
        saw_posts = True
        for item in raw:
            author = item.get("author")
            if isinstance(author, dict) and (uid := author.get("uid")):
                account.uid = str(uid)
                account.name = author.get("nickname") or account.name
                total = author.get("aweme_count")
                if type(total) is int and total >= len(raw):
                    account.total = total
                break
        return await cli.extractor.run(
            raw,
            BaseTextLogger(),
            type_="batch",
            name=account.name,
            mark="",
            earliest=api.earliest,
            latest=api.latest,
        )

    await collect_works(account, api.request_post_page, normalize, selection, cancelled)
    if account.stop is StopReason.END and not saw_posts:
        # Empty post lists can also be returned for invented or unavailable IDs.
        profile = await User(cli.parameter, sec_user_id=sec_user_id).run()
        if cancelled.is_set():
            account.stop = StopReason.CANCELLED
        elif not profile:
            account.stop = StopReason.UNCONFIRMED_ACCOUNT
        else:
            account.uid = str(profile["uid"])
            account.name = profile.get("nickname", "")
            total = profile.get("aweme_count")
            account.total = total if type(total) is int and total >= 0 else None
            if account.total:
                account.stop = StopReason.WORKS_UNAVAILABLE
    if account.total is not None and account.total < len(account.works):
        account.total = None
    return account
