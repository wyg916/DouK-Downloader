# ============================================================
# Declaration
#
# Adapted from the WebSign implementation in:
# https://github.com/Evil0ctal/Douyin_TikTok_Download_API
# src/dtk/signing/native/websign.py
#
# Portions Copyright (c) Evil0ctal, Apache License 2.0.
# Adapted for DouK-Downloader's request pipeline.
# ============================================================
from hashlib import md5
from time import time
from urllib.parse import quote, unquote, urlsplit

SALT = "A96D855A08C0A9707F8BEF0D9A527E4E"
SIGNATURE_PARAM = "x-secsdk-web-signature"
UIFID_PARAM = "uifid"
TIMESTAMP_PARAM = "timestamp"

DOUYIN_SIGNED_PATHS: frozenset[str] = frozenset(
    {
        "/aweme/v1/web/aweme/detail/",
        "/aweme/v1/web/aweme/post/",
        "/aweme/v1/web/aweme/favorite/",
        "/aweme/v1/web/aweme/listcollection/",
        "/aweme/v1/web/mix/aweme/",
        "/aweme/v1/web/tab/feed/",
        "/aweme/v1/web/mix/list/",
        "/aweme/v1/web/music/aweme/",
        "/aweme/v1/web/music/list/",
        "/aweme/v1/web/mix/detail/",
        "/aweme/v1/web/mix/listcollection/",
        "/aweme/v1/web/music/detail/",
        "/aweme/v1/web/collects/list/",
        "/aweme/v1/web/collects/video/list/",
    }
)


def _query_pairs(query: str) -> list[tuple[str, str]]:
    """Decode percent escapes while preserving literal plus signs."""
    pairs: list[tuple[str, str]] = []
    for part in query.split("&"):
        if not part:
            continue
        name, _, value = part.partition("=")
        pairs.append((unquote(name), unquote(value)))
    return pairs


def _encode_pairs(pairs: list[tuple[str, str]]) -> str:
    return "&".join(
        f"{quote(name, safe='*-._')}={quote(value, safe='*-._')}"
        for name, value in pairs
    )


def normalize_query(query: str) -> str:
    return _encode_pairs(_query_pairs(query))


def is_sign_protected(url: str) -> bool:
    path = urlsplit(url).path or "/"
    if not path.startswith("/"):
        path = "/" + path
    if not path.endswith("/"):
        path += "/"
    return path in DOUYIN_SIGNED_PATHS


def get_query_value(query: str, name: str) -> str:
    return next((value for key, value in _query_pairs(query) if key == name), "")


def sign(
    query: str,
    uifid: str,
    *,
    timestamp: int | None = None,
) -> tuple[str, str]:
    """Append the timestamp and UIFID-bound WebSign signature."""
    stamp = str(int(time() if timestamp is None else timestamp))
    pairs = _query_pairs(query)
    if not any(name == UIFID_PARAM for name, _ in pairs):
        pairs.append((UIFID_PARAM, uifid))
    pairs.append((TIMESTAMP_PARAM, stamp))
    hashed = _encode_pairs(pairs)
    signature = md5(f"{uifid}_{stamp}_{SALT}_{hashed}".encode()).hexdigest()
    return f"{hashed}&{SIGNATURE_PARAM}={signature}", signature


def sign_if_required(url: str, query: str) -> str:
    if not is_sign_protected(url):
        return query
    uifid = get_query_value(query, UIFID_PARAM)
    return sign(query, uifid)[0] if uifid else query
