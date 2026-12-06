from json.decoder import JSONDecodeError
from re import sub
from ssl import SSLError
from typing import TYPE_CHECKING, Union

from curl_cffi.requests.exceptions import (
    HTTPError as CurlHTTPError,
    RequestException as CurlRequestError,
    Timeout as CurlTimeout,
)
from httpx import HTTPStatusError, NetworkError, RequestError, TimeoutException

from ..translation import _

if TYPE_CHECKING:
    from ..record import BaseLogger, LoggerManager

__all__ = [
    "capture_error_params",
    "capture_error_request",
]


def _safe_error(error: Exception) -> str:
    """Remove URL credentials and query values from transport errors."""
    message = sub(
        r"(?i)\b((?:https?|socks5h?)://)[^/@\s'\"]+@",
        r"\1<redacted>@",
        str(error),
    )
    return sub(r"(https?://[^?\s'\"]+)\?[^\s'\"]+", r"\1?<redacted>", message)


def capture_error_params(function):
    async def inner(logger: Union["BaseLogger", "LoggerManager"], *args, **kwargs):
        try:
            return await function(logger, *args, **kwargs)
        except (
            JSONDecodeError,
            UnicodeDecodeError,
        ):
            logger.error(_("响应内容不是有效的 JSON 数据"))
        except (HTTPStatusError, CurlHTTPError) as e:
            logger.error(_("响应码异常：{error}").format(error=_safe_error(e)))
        except NetworkError as e:
            logger.error(_("网络异常：{error}").format(error=_safe_error(e)))
        except (TimeoutException, CurlTimeout) as e:
            logger.error(_("请求超时：{error}").format(error=_safe_error(e)))
        except (
            RequestError,
            CurlRequestError,
            SSLError,
        ) as e:
            logger.error(_("网络异常：{error}").format(error=_safe_error(e)))
        return None

    return inner


def capture_error_request(function):
    async def inner(self, *args, **kwargs):
        try:
            return await function(self, *args, **kwargs)
        except (JSONDecodeError, UnicodeDecodeError):
            self.log.error(_("响应内容不是有效的 JSON 数据，请尝试更新 Cookie！"))
        except (HTTPStatusError, CurlHTTPError) as e:
            self.log.error(_("响应码异常：{error}").format(error=_safe_error(e)))
        except NetworkError as e:
            self.log.error(_("网络异常：{error}").format(error=_safe_error(e)))
        except (TimeoutException, CurlTimeout) as e:
            self.log.error(_("请求超时：{error}").format(error=_safe_error(e)))
        except (
            RequestError,
            CurlRequestError,
            SSLError,
        ) as e:
            self.log.error(_("网络异常：{error}").format(error=_safe_error(e)))
        return None

    return inner
