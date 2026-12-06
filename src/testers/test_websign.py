from src.encrypt.websign import (
    SIGNATURE_PARAM,
    normalize_query,
    sign,
    sign_if_required,
)
from src.interface.template import _redact_headers
from src.tools.capture import _safe_error
from src.tools.http_privacy import scoped_headers


def test_websign_matches_known_signature_and_preserves_literal_plus() -> None:
    signed, signature = sign(
        "uifid=a+b%2Bc&x=hello%20world",
        "a+b+c",
        timestamp=1_700_000_000,
    )

    assert signature == "83bcd3d51a7c3f9bf9e0155b16819467"
    assert signed == (
        "uifid=a%2Bb%2Bc&x=hello%20world&timestamp=1700000000&"
        "x-secsdk-web-signature=83bcd3d51a7c3f9bf9e0155b16819467"
    )


def test_websign_only_applies_to_protected_douyin_paths() -> None:
    query = "uifid=test-id&count=1&a_bogus=test"

    protected = sign_if_required(
        "https://www.douyin.com/aweme/v1/web/aweme/post/",
        query,
    )
    unprotected = sign_if_required(
        "https://www.douyin.com/aweme/v1/web/user/profile/other/",
        query,
    )

    assert f"&{SIGNATURE_PARAM}=" in protected
    assert "&timestamp=" in protected
    assert unprotected == query


def test_websign_skips_protected_request_without_uifid() -> None:
    query = "count=1&a_bogus=test"

    assert (
        sign_if_required(
            "https://www.douyin.com/aweme/v1/web/aweme/post/",
            query,
        )
        == query
    )


def test_query_normalization_and_error_redaction() -> None:
    assert normalize_query("token=a+b%2Bc&blank=") == "token=a%2Bb%2Bc&blank="
    error = RuntimeError(
        "403 for https://www.douyin.com/api/?msToken=secret&uifid=secret2"
    )

    redacted = _safe_error(error)

    assert "secret" not in redacted
    assert redacted.endswith("?<redacted>")


def test_sensitive_headers_are_redacted_case_insensitively() -> None:
    redacted = _redact_headers(
        {
            "Cookie": "session=secret",
            "UIFID": "secret-device-id",
            "Set-Cookie": "session=new-secret",
            "User-Agent": "browser",
        }
    )

    assert redacted == {
        "Cookie": "<redacted>",
        "UIFID": "<redacted>",
        "Set-Cookie": "<redacted>",
        "User-Agent": "browser",
    }


def test_request_credentials_are_limited_to_configured_https_origin() -> None:
    headers = {"Cookie": "session=fixture", "Authorization": "fixture", "Accept": "*/*"}
    assert (
        scoped_headers(headers, "https://www.douyin.com/user/example", "www.douyin.com")
        == headers
    )
    assert scoped_headers(
        headers, "https://example.invalid/media", "www.douyin.com"
    ) == {"Accept": "*/*"}
    assert scoped_headers(
        headers, "http://www.douyin.com/user/example", "www.douyin.com"
    ) == {"Accept": "*/*"}


def test_transport_error_redacts_proxy_credentials() -> None:
    error = RuntimeError(
        "Failed to connect to https://fixture-user:fixture-password@example.invalid/api?fixture=query"
    )
    message = _safe_error(error)
    assert "fixture-user" not in message
    assert "fixture-password" not in message
    assert message.endswith("example.invalid/api?<redacted>")
