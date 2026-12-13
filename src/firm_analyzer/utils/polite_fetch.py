"""A small, polite HTTP client for the crawlers (job boards, 병역일터 lists).

Every crawler in this project reads public pages of sites that did not ask to be
crawled, so they all go through here:

- one request at a time, with a pause between two requests to the same host,
- robots.txt is read once per host and obeyed (a site without one allows everything),
- a plain User-Agent, replaceable with `CRAWL_USER_AGENT` so an operator can add a
  contact address,
- pages decoded as UTF-8 or CP949, whichever fits (older Korean sites use CP949).

Crawlers that read many sites at once give each worker its own `fork()`. A fork
with `shared_pace` waits between any two of its requests, whatever the host: for
the sites of one hosting platform, which are one server behind many names.
`https_only` refuses plain-http addresses and redirects to them.

Nothing here logs in, sends cookies it was not given, or retries a refusal.
"""

from __future__ import annotations

import os
import time
from typing import Callable, Optional
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; listing-index-crawler)"
DEFAULT_DELAY = 1.5
DEFAULT_TIMEOUT = 30
#: Server-side failures worth one more try. A 403 or 404 is an answer, not a failure.
RETRY_STATUS = {500, 502, 503, 504}


class FetchError(RuntimeError):
    """A page that could not be read. The message is safe to print."""


class RobotsDisallowed(FetchError):
    """The site's robots.txt asks crawlers to stay away from this address."""


def decode(payload: bytes) -> str:
    """Bytes of a Korean page as text: UTF-8 first, then CP949."""
    for encoding in ("utf-8", "cp949"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    return payload.decode("utf-8", errors="replace")


class PoliteFetcher:
    """GET pages slowly and only where robots.txt allows.

    `sleep` and `clock` exist so tests can run without waiting; `session` so they
    can run without a network.
    """

    def __init__(
        self,
        delay: float = DEFAULT_DELAY,
        timeout: float = DEFAULT_TIMEOUT,
        user_agent: Optional[str] = None,
        session: Optional[requests.Session] = None,
        respect_robots: bool = True,
        retries: int = 1,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        shared_pace: bool = False,
        https_only: bool = False,
    ):
        self.delay = max(0.0, float(delay))
        self.timeout = timeout
        self.user_agent = user_agent or os.getenv("CRAWL_USER_AGENT") or DEFAULT_USER_AGENT
        self.session = session or requests.Session()
        self.respect_robots = respect_robots
        self.retries = max(0, int(retries))
        self.shared_pace = shared_pace
        self.https_only = https_only
        self._sleep = sleep
        self._clock = clock
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, Optional[RobotFileParser]] = {}
        self._own_requests = 0
        self._forks: list["PoliteFetcher"] = []

    @property
    def requests_made(self) -> int:
        """Requests sent by this fetcher and its forks, robots.txt included: what a run cost the sites."""
        return self._own_requests + sum(child.requests_made for child in self._forks)

    def fork(self, shared_pace: bool = False, timeout: Optional[float] = None,
             retries: Optional[int] = None, https_only: Optional[bool] = None,
             session: Optional[requests.Session] = None) -> "PoliteFetcher":
        """A fetcher with the same manners and its own connection, for one worker thread."""
        child = PoliteFetcher(
            delay=self.delay, timeout=timeout or self.timeout, user_agent=self.user_agent, session=session,
            respect_robots=self.respect_robots, retries=self.retries if retries is None else retries,
            sleep=self._sleep, clock=self._clock, shared_pace=shared_pace,
            https_only=self.https_only if https_only is None else https_only,
        )
        self._forks.append(child)
        return child

    # -- robots.txt ---------------------------------------------------------

    def _robots_for(self, url: str) -> Optional[RobotFileParser]:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        parser: Optional[RobotFileParser] = None
        try:
            response = self._send(f"{origin}/robots.txt")
        except FetchError:
            response = None
        # No robots.txt (any 4xx) means no rules. A site that answers with an HTML
        # error page under 200 has no rules either.
        if response is not None and response.status_code == 200:
            text = decode(response.content)
            if "<html" not in text[:500].lower():
                parser = RobotFileParser()
                parser.parse(text.splitlines())
        self._robots[origin] = parser
        return parser

    def allowed(self, url: str) -> bool:
        """Whether robots.txt lets this client read `url`."""
        if not self.respect_robots:
            return True
        parser = self._robots_for(url)
        return parser is None or parser.can_fetch(self.user_agent, url)

    # -- requests -----------------------------------------------------------

    def _pace_key(self, host: str) -> str:
        return "*" if self.shared_pace else host

    def _wait(self, host: str) -> None:
        last = self._last_request.get(self._pace_key(host))
        if last is not None:
            remaining = self.delay - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)

    def _send(self, url: str, params: Optional[dict] = None) -> requests.Response:
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            self._wait(host)
            try:
                response = self.session.get(
                    url, params=params, timeout=self.timeout,
                    headers={"User-Agent": self.user_agent, "Accept-Language": "ko,en;q=0.5"},
                )
            except requests.RequestException as exc:
                response, error = None, exc
            finally:
                self._last_request[self._pace_key(host)] = self._clock()
                self._own_requests += 1
            if response is not None and response.status_code not in RETRY_STATUS:
                return response
            if attempt >= self.retries:
                if response is not None:
                    return response
                raise FetchError(f"{host} 에 연결하지 못했습니다: {type(error).__name__}") from error
            attempt += 1
            self._sleep(self.delay * 2 * attempt)

    def get_response(self, url: str, params: Optional[dict] = None) -> requests.Response:
        """The response for `url`, after the robots.txt check; raises on a non-200 answer.

        A redirect to another host is checked against that host's robots.txt too.
        """
        if self.https_only and urlsplit(url).scheme != "https":
            raise FetchError(f"https 가 아닌 주소는 읽지 않습니다: {url}")
        if not self.allowed(url):
            raise RobotsDisallowed(f"robots.txt 가 이 주소의 수집을 허용하지 않습니다: {url}")
        response = self._send(url, params)
        if response.status_code != 200:
            raise FetchError(f"{urlsplit(url).netloc} 가 HTTP {response.status_code} 로 응답했습니다: {url}")
        final = getattr(response, "url", None) or url
        if self.https_only and urlsplit(final).scheme != "https":
            raise FetchError(f"{urlsplit(url).netloc} 가 https 가 아닌 주소로 넘깁니다")
        if urlsplit(final).netloc != urlsplit(url).netloc and not self.allowed(final):
            raise RobotsDisallowed(f"robots.txt 가 이 주소의 수집을 허용하지 않습니다: {final}")
        return response

    def get(self, url: str, params: Optional[dict] = None) -> str:
        """The page at `url` as text."""
        return decode(self.get_response(url, params).content)

    def get_page(self, url: str) -> tuple[str, str]:
        """The page at `url` as (the address it was finally served from, its text)."""
        response = self.get_response(url)
        return getattr(response, "url", None) or url, decode(response.content)

    def get_bytes(self, url: str, params: Optional[dict] = None) -> bytes:
        """The file at `url`, for attachments such as the 인원배정 PDF."""
        return self.get_response(url, params).content
