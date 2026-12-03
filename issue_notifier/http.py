"""Only the explicitly invoked get() can access the network."""
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .client import Cancelled, MAX_BYTES, NotifierError, Response, verify_url


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise NotifierError("Redirect запрещён; проверьте привязку репозитория вручную.")


class HttpTransport:
    def get(self, url, headers, timeout, stop):
        verify_url(url)
        allowed = {"Accept", "X-GitHub-Api-Version", "User-Agent", "If-None-Match"}
        if set(headers) - allowed:
            raise NotifierError("Недопустимые заголовки запроса.")
        if stop.is_set():
            raise Cancelled("Остановлено до запроса.")
        request = Request(url, headers=headers, method="GET")
        # No proxy credentials from the environment, cookies, auth handlers or redirects.
        opener = build_opener(ProxyHandler({}), NoRedirect())
        deadline = time.monotonic() + timeout
        try:
            response = opener.open(request, timeout=timeout)
        except HTTPError as error:
            try:
                return Response(error.code, dict(error.headers))
            finally:
                error.close()
        with response:
            data = bytearray()
            while True:
                if stop.is_set():
                    raise Cancelled("Остановлено; checkpoint не изменён.")
                if time.monotonic() > deadline:
                    raise TimeoutError("HTTP deadline")
                chunk = response.read1(min(65536, MAX_BYTES + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise NotifierError("Ответ превышает 1 МиБ.")
            return Response(response.status, dict(response.headers), bytes(data))
