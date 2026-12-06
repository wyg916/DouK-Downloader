import asyncio
from threading import Event
from types import SimpleNamespace

import pytest

from src.gui_edition import account_batch
from src.gui_edition.account_batch import (
    AccountPreview,
    BatchSelection,
    StopReason,
    collect_works,
    parse_limit,
)
from src.interface.search import Search, SearchIssue


def page(ids, cursor, *, more=1):
    return {
        "status_code": 0,
        "has_more": more,
        "max_cursor": cursor,
        "aweme_list": [
            {
                "aweme_id": str(i),
                "type": "图集" if i % 2 else "视频",
                "static_cover": i % 3 == 0,
            }
            for i in ids
        ],
    }


def collect(pages, limit, *, media=("视频", "图集"), cover=False, cancel_at=None):
    calls = []
    cancelled = Event()

    async def request(cursor):
        calls.append(cursor)
        if cursor == cancel_at:
            cancelled.set()
        return pages[cursor]

    async def normalize(raw):
        return [{**item, "id": item["aweme_id"]} for item in raw]

    result = asyncio.run(
        collect_works(
            AccountPreview("123"),
            request,
            normalize,
            BatchSelection(limit, frozenset(media), cover),
            cancelled,
        )
    )
    return result, calls


def test_fifty_per_account_preserves_order_and_stops_requesting_pages():
    pages = {
        0: page([35, *range(18)], 1),
        1: page(range(17, 37), 2),
        2: page(range(35, 55), 3),
    }
    a, called_a = collect(pages, 50)
    b, called_b = collect(pages, 50)
    expected = ["35", *(str(i) for i in range(50) if i != 35)]
    assert called_a == called_b == [0, 1, 2]
    assert a.stop is b.stop is StopReason.LIMIT
    assert (
        [work["id"] for work in a.works] == [work["id"] for work in b.works] == expected
    )


@pytest.mark.parametrize(
    "second,reason",
    [
        (page([], 1, more=0), StopReason.END),
        ({"status_code": 0}, StopReason.LOGIN),
        ({"status_code": 8}, StopReason.LOGIN),
        (None, StopReason.NETWORK),
        ({"status_code": 0, "aweme_list": [], "has_more": None}, StopReason.INVALID),
        (page(range(18), 2), StopReason.REPEATED),
        (page(range(18), 2, more=0), StopReason.REPEATED),
        (page([], 1), StopReason.REPEATED),
    ],
)
def test_eighteen_can_mean_complete_or_interrupted(second, reason):
    result, calls = collect({0: page(range(18), 1), 1: second}, 50)
    assert len(result.works) == 18
    assert calls == [0, 1]
    assert result.stop is reason
    assert ("未取完" in result.summary) == (reason is not StopReason.END)


def test_filter_before_count_and_cover_only():
    pages = {0: page(range(1, 15), 1, more=0)}
    result, calls = collect(pages, 2, media=("视频",))
    assert calls == [0]
    assert [work["id"] for work in result.works] == ["2", "4"]
    assert result.stop is StopReason.LIMIT
    result, _ = collect(pages, None, media=(), cover=True)
    assert [work["id"] for work in result.works] == ["3", "6", "9", "12"]
    assert result.stop is StopReason.END


def test_hundred_stops_at_limit_and_all_reaches_a_terminal_page():
    pages = {
        index: page(range(index * 18, (index + 1) * 18), index + 1, more=int(index < 6))
        for index in range(7)
    }
    limited, limited_calls = collect(pages, 100)
    complete, complete_calls = collect(pages, None)
    assert limited.stop is StopReason.LIMIT
    assert limited_calls == list(range(6))
    assert [work["id"] for work in limited.works] == [str(i) for i in range(100)]
    assert complete.stop is StopReason.END
    assert complete_calls == list(range(7))
    assert len(complete.works) == 126


def test_cancel_keeps_completed_pages():
    result, calls = collect(
        {0: page(range(18), 1), 1: page(range(18, 36), 2)}, 100, cancel_at=1
    )
    assert calls == [0, 1]
    assert len(result.works) == 18
    assert result.stop is StopReason.CANCELLED


@pytest.mark.parametrize(
    "failure,reason",
    [
        ("request", StopReason.NETWORK),
        ("normalize", StopReason.INVALID),
    ],
)
def test_exception_preserves_the_previous_page(failure, reason):
    async def request(cursor):
        if cursor and failure == "request":
            raise TimeoutError
        return page([cursor + 1], cursor + 1)

    async def normalize(raw):
        if raw[0]["aweme_id"] == "2":
            raise ValueError
        return [{"id": "1", "type": "图集"}]

    result = asyncio.run(
        collect_works(
            AccountPreview("123"),
            request,
            normalize,
            BatchSelection(50, frozenset({"图集"}), False),
            Event(),
        )
    )
    assert result.stop is reason
    assert [work["id"] for work in result.works] == ["1"]


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "1e2", "", "+2"])
def test_invalid_custom_range(value):
    with pytest.raises(ValueError, match="大于 0"):
        parse_limit("自定义", value)


def test_range_options_and_empty_terminal():
    assert parse_limit("自定义", " 1 ") == 1
    assert parse_limit("前 50 条", "") == 50
    assert parse_limit("前 100 条", "") == 100
    assert parse_limit("全部", "no") is None
    result, _ = collect({0: page([], 0, more=0)}, None)
    assert result.stop is StopReason.END
    assert not result.works


@pytest.mark.parametrize(
    "raw,profile,expected",
    [
        ([], [], StopReason.UNCONFIRMED_ACCOUNT),
        ([], {"uid": "912", "nickname": "empty", "aweme_count": 0}, StopReason.END),
        (
            [],
            {"uid": "912", "nickname": "hidden", "aweme_count": 15},
            StopReason.WORKS_UNAVAILABLE,
        ),
        (
            [{"aweme_id": "1", "author": {"uid": "912", "nickname": "author"}}],
            None,
            StopReason.END,
        ),
    ],
)
def test_empty_page_needs_an_independent_account_identity(
    monkeypatch, raw, profile, expected
):
    profile_requests = []

    async def resolve(link):
        return "fixture"

    async def request(cursor):
        assert cursor == 0
        return {"status_code": 0, "has_more": 0, "aweme_list": raw}

    async def normalize(works, _recorder, **kwargs):
        return [{"id": work["aweme_id"], "type": "视频"} for work in works]

    async def fetch_profile():
        profile_requests.append(True)
        return profile

    cli = SimpleNamespace(
        parameter=object(),
        check_sec_user_id=resolve,
        extractor=SimpleNamespace(run=normalize),
    )
    monkeypatch.setattr(
        account_batch,
        "Account",
        lambda *args, **kwargs: SimpleNamespace(
            request_post_page=request,
            earliest=None,
            latest=None,
        ),
    )
    monkeypatch.setattr(
        account_batch,
        "User",
        lambda *args, **kwargs: SimpleNamespace(run=fetch_profile),
    )
    result = asyncio.run(
        account_batch.preview_homepage(
            cli,
            "https://www.douyin.com/user/fixture",
            BatchSelection(
                50,
                frozenset({"视频"}),
                False,
            ),
            Event(),
        )
    )
    assert result.stop is expected
    assert len(profile_requests) == (0 if raw else 1)
    if raw or profile:
        assert result.uid == "912"


def test_search_verification_is_distinct_from_an_empty_result_and_keeps_previous_items():
    search = Search.__new__(Search)
    search.type = "general"
    search.response = []
    search.issue = None
    search.finished = False
    search.offset = 0
    search.search_id = None
    search.check_response(
        {"data": [{"item": 1}], "status_code": 0, "cursor": 10, "has_more": 1}, "data"
    )
    search.check_response(
        {
            "data": [],
            "status_code": 0,
            "search_nil_info": {"search_nil_type": "verify_check"},
        },
        "data",
    )
    assert search.issue is SearchIssue.VERIFICATION
    assert search.finished
    assert search.response == [{"item": 1}]

    search.issue = None
    search.response.clear()
    search.check_response({"data": [], "status_code": 0, "has_more": 0}, "data")
    assert search.issue is None
    assert search.response == [[]]
