from dataclasses import dataclass
import json
import re
import threading
import time
import unicodedata
from urllib.parse import parse_qs, urlencode, urlsplit

REPOSITORY = "yashynvalerii-dev/ai-assistant-desktop"
ENDPOINT = f"https://api.github.com/repos/{REPOSITORY}/issues"
MAX_BYTES = 1_048_576
MAX_PAGES = 10
MAX_SEEN = 10_000


class NotifierError(ValueError):
    pass


class Cancelled(NotifierError):
    pass


def page_url(page):
    if type(page) is not int or not 1 <= page <= MAX_PAGES:
        raise NotifierError("Превышено допустимое число страниц.")
    return ENDPOINT + "?" + urlencode(dict(state="all", sort="created", direction="asc", per_page=100, page=page))


def verify_url(url):
    if type(url) is not str:
        raise NotifierError("Недопустимый адрес API.")
    parts = urlsplit(url)
    expected = urlsplit(ENDPOINT)
    if (parts.scheme, parts.netloc, parts.path, parts.fragment) != ("https", "api.github.com", expected.path, ""):
        raise NotifierError("Разрешён только фиксированный GitHub Issues endpoint.")
    query = parse_qs(parts.query, keep_blank_values=True)
    try:
        page = int(query["page"][0])
    except (ValueError, KeyError, IndexError) as error:
        raise NotifierError("Неверная pagination-ссылка.") from error
    if query != parse_qs(urlsplit(page_url(page)).query):
        raise NotifierError("Неизвестные/повторяющиеся параметры pagination.")
    return page


def next_page(link, current):
    if not link:
        return None
    if type(link) is not str or len(link) > 4096:
        raise NotifierError("Неверный Link header.")
    matches = []
    for part in link.split(","):
        match = re.fullmatch(r'\s*<([^>]+)>\s*;\s*rel="(next|prev|first|last)"\s*', part)
        if match is None:
            raise NotifierError("Неподдерживаемый Link header; обход неполон.")
        verify_url(match[1])
        if match[2] == "next":
            matches.append(match[1])
    if len(matches) > 1:
        raise NotifierError("Несколько next-ссылок.")
    if not matches:
        return None
    page = verify_url(matches[0])
    if page != current + 1:
        raise NotifierError("Повтор/пропуск страницы.")
    return page


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise NotifierError("Повторяющийся JSON-ключ.")
        result[key] = value
    return result


def _constant(_value):
    raise NotifierError("Недопустимое JSON-число.")


def decode(data):
    if type(data) is not bytes or len(data) > MAX_BYTES:
        raise NotifierError("Ответ/состояние превышает лимит 1 МиБ.")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise NotifierError("Неверный UTF-8 JSON.") from error


def integer(value, maximum=2**63 - 1):
    if type(value) is not int or not 1 <= value <= maximum:
        raise NotifierError("Неверный идентификатор.")
    return value


def etag(value):
    if value is not None and (type(value) is not str or len(value) > 512
                              or any(ord(c) < 32 or ord(c) > 126 for c in value)):
        raise NotifierError("Неверный ETag.")
    return value


def empty_state():
    return {"version": 1, "repository": REPOSITORY, "initialized": False, "seen": [], "pages": {}}


def validate_state(raw):
    if (type(raw) is not dict or set(raw) != {"version", "repository", "initialized", "seen", "pages"}
            or type(raw["version"]) is not int or raw["version"] != 1
            or raw["repository"] != REPOSITORY or type(raw["initialized"]) is not bool):
        raise NotifierError("Повреждённое или чужое состояние; файл не изменён.")
    seen, pages = raw["seen"], raw["pages"]
    if type(seen) is not list or len(seen) > MAX_SEEN:
        raise NotifierError("Неверный seen.")
    ids = {integer(x) for x in seen}
    if len(ids) != len(seen) or type(pages) is not dict or len(pages) > MAX_PAGES:
        raise NotifierError("Неверные/повторяющиеся записи состояния.")
    for key, value in pages.items():
        if type(key) is not str or key not in {str(n) for n in range(1, MAX_PAGES + 1)}:
            raise NotifierError("Неверная страница состояния.")
        if type(value) is not dict or set(value) != {"etag", "ids", "next"}:
            raise NotifierError("Неверный page cache.")
        etag(value["etag"])
        if (type(value["ids"]) is not list or len(value["ids"]) > 100
                or any(integer(x) not in ids for x in value["ids"])):
            raise NotifierError("Повреждённые ID page cache.")
        if value["next"] is not None and (type(value["next"]) is not int
                                          or value["next"] != int(key) + 1 or value["next"] > MAX_PAGES):
            raise NotifierError("Неверная cached next-ссылка.")
    if not raw["initialized"] and (seen or pages):
        raise NotifierError("Несогласованная базовая отметка.")
    return raw


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict
    body: bytes = b""


@dataclass(frozen=True)
class Issue:
    id: int
    number: int
    title: str
    state: str

    @property
    def url(self):
        return f"https://github.com/{REPOSITORY}/issues/{self.number}"


def parse_issues(body):
    raw = decode(body)
    if type(raw) is not list or len(raw) > 100:
        raise NotifierError("Неверный список Issues.")
    result = []
    for value in raw:
        if type(value) is not dict:
            raise NotifierError("Неверная запись Issue.")
        if "pull_request" in value:
            continue
        try:
            ident, number = integer(value["id"]), integer(value["number"], 10**9)
            title, state = value["title"], value["state"]
        except KeyError as error:
            raise NotifierError("Неполная запись Issue.") from error
        if type(title) is not str or len(title) > 4096 or state not in ("open", "closed"):
            raise NotifierError("Неверный заголовок/состояние Issue.")
        title = "".join(c for c in title if not unicodedata.category(c).startswith("C"))[:200]
        result.append(Issue(ident, number, title, state))
    return result


class Checker:
    def __init__(self, transport, clock=time.monotonic):
        self.transport, self.clock = transport, clock

    def check(self, state, stop=None):
        state = validate_state(state)
        stop = stop if stop is not None else threading.Event()
        deadline = self.clock() + 20.0
        seen, pending, pages = set(state["seen"]), {}, {}
        page = 1
        while page is not None:
            if stop.is_set():
                raise Cancelled("Проверка остановлена; checkpoint не изменён.")
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise NotifierError("Истекло время проверки; checkpoint не изменён.")
            cached = state["pages"].get(str(page))
            headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                       "User-Agent": "AI-Assistant-Desktop-Notifier/0.1"}
            if cached and cached["etag"]:
                headers["If-None-Match"] = cached["etag"]
            try:
                response = self.transport.get(page_url(page), headers, min(5.0, remaining), stop)
            except (OSError, TimeoutError) as error:
                raise NotifierError("Сеть недоступна/таймаут; checkpoint не изменён.") from error
            if stop.is_set():
                raise Cancelled("Проверка остановлена; checkpoint не изменён.")
            if self.clock() > deadline:
                raise NotifierError("Истекло время проверки; checkpoint не изменён.")
            response_headers = {k.lower(): v for k, v in response.headers.items()}
            if response.status in (403, 429):
                retry = response_headers.get("retry-after", "")
                retry = retry if type(retry) is str and retry.isdigit() and len(retry) < 10 else "не указан"
                raise NotifierError(f"GitHub ограничил запрос (HTTP {response.status}); Retry-After: {retry}. Автоповтора нет.")
            if response.status == 304:
                if cached is None or not cached["etag"]:
                    raise NotifierError("304 без соответствующего cache.")
                pages[str(page)] = dict(cached)
                page = cached["next"]  # A 304 on page 1 must not skip other pages.
                continue
            if response.status != 200:
                raise NotifierError(f"Ответ GitHub HTTP {response.status}; состояние не изменено.")
            issues = parse_issues(response.body)
            following = next_page(response_headers.get("link"), page)
            page_ids = []
            for issue in issues:
                page_ids.append(issue.id)
                if issue.id not in seen:
                    pending[issue.id] = issue
            pages[str(page)] = {"etag": etag(response_headers.get("etag")), "ids": page_ids, "next": following}
            page = following
        new_seen = sorted(seen | set(pending))
        if len(new_seen) > MAX_SEEN:
            raise NotifierError("Лимит локальных ID; требуется ручное обслуживание состояния.")
        updated = {"version": 1, "repository": REPOSITORY, "initialized": True,
                   "seen": new_seen, "pages": pages}
        validate_state(updated)
        return (list(pending.values()) if state["initialized"] else []), updated
