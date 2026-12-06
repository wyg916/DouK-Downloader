"""Limit credential propagation and sanitize HTTP headers used in logs."""

from urllib.parse import urlsplit


SENSITIVE_HEADER_NAMES = {
    "authorization",
    "cookie",
    "location",
    "proxy-authorization",
    "set-cookie",
    "uifid",
    "x-ms-token",
    "x-secsdk-web-signature",
    "x-tt-token",
}


def redact_headers(headers) -> dict:
    return {
        key: "<redacted>" if key.lower() in SENSITIVE_HEADER_NAMES else value
        for key, value in headers.items()
    }


def scoped_headers(headers, url: str, hostname: str) -> dict:
    target = urlsplit(url)
    if (
        target.scheme == "https"
        and target.hostname == hostname
        and target.port in (None, 443)
    ):
        return dict(headers)
    return {
        key: value
        for key, value in headers.items()
        if key.lower() not in SENSITIVE_HEADER_NAMES
    }
