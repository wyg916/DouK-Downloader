"""Read-only current-account verification for the configured Douyin session."""

from dataclasses import dataclass
from enum import Enum

from curl_cffi.requests.exceptions import RequestException

from ..custom import IMPERSONATE, USERAGENT
from ..tools import create_api_client

HOME = "https://www.douyin.com/"
SELF_PROFILE = HOME + "aweme/v1/web/user/profile/self/"
SELF_PARAMS = {"aid": "6383", "device_platform": "webapp"}
LOGIN_REQUIRED = {8, 401}


class SessionState(Enum):
    VERIFIED = "verified"
    GUEST = "guest"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SessionCheck:
    state: SessionState
    account_id: str = ""


def check_self_profile(status: int, payload: object) -> SessionCheck:
    if status == 401:
        return SessionCheck(SessionState.GUEST)
    if status != 200 or not isinstance(payload, dict):
        return SessionCheck(SessionState.UNKNOWN)
    code = payload.get("status_code")
    if isinstance(code, int) and code in LOGIN_REQUIRED:
        return SessionCheck(SessionState.GUEST)
    if code == 0 and isinstance(user := payload.get("user"), dict):
        uid = user.get("uid")
        if (
            (type(uid) is int or isinstance(uid, str))
            and str(uid).isdigit()
            and int(uid) > 0
        ):
            return SessionCheck(SessionState.VERIFIED, str(uid))
    return SessionCheck(SessionState.UNKNOWN)


async def verify_configured_session(config: dict) -> SessionCheck:
    # The same header construction and client factory are used for Douyin data requests.
    from ..config import Parameter

    cookie = Parameter.douyin_cookie_header(config.get("cookie"))
    if not cookie:
        return SessionCheck(SessionState.GUEST)
    browser = config.get("browser_info") or {}
    proxy = config.get("proxy")
    if isinstance(proxy, dict):
        proxy = proxy.get("https://")
    try:
        async with create_api_client(
            timeout=10,
            proxy=proxy or None,
            impersonate=browser.get("impersonate") or IMPERSONATE,
            allow_redirects=False,
            verify=True,
        ) as client:
            response = await client.get(
                SELF_PROFILE,
                params=SELF_PARAMS,
                headers={
                    "Cookie": cookie,
                    "Referer": HOME,
                    "User-Agent": browser.get("User-Agent") or USERAGENT,
                    "Accept": "application/json",
                },
            )
        payload = response.json() if response.status_code == 200 else None
        return check_self_profile(response.status_code, payload)
    except (RequestException, ValueError, TypeError):
        return SessionCheck(SessionState.UNKNOWN)
