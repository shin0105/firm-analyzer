#!/usr/bin/env python3
"""Tests for the crawlers' HTTP client (`firm_analyzer.utils.polite_fetch`).

A fake session stands in for the network and a fake clock for time, so the
pauses are checked without waiting.
"""

import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.utils.polite_fetch import (  # noqa: E402
    DEFAULT_USER_AGENT, FetchError, PoliteFetcher, RobotsDisallowed, decode,
)


class Response:
    def __init__(self, status=200, body="", url=None):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else body.encode("utf-8")
        #: Where the answer finally came from, when the site redirected.
        self.url = url


class Session:
    """Answers by address; a list of answers is handed out one per request."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        answer = self.pages.get(url, Response(404))
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Clock:
    def __init__(self):
        self.now = 100.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 3))
        self.now += seconds


def fetcher(pages, **options):
    clock = Clock()
    session = Session(pages)
    client = PoliteFetcher(session=session, sleep=clock.sleep, clock=clock, **options)
    return client, session, clock


SITE = "https://board.example"


def test_reads_a_page_after_checking_robots():
    client, session, _ = fetcher({f"{SITE}/list": Response(200, "<p>목록</p>")})
    assert client.get(f"{SITE}/list", params={"page": 2}) == "<p>목록</p>"
    assert [call["url"] for call in session.calls] == [f"{SITE}/robots.txt", f"{SITE}/list"]
    assert session.calls[1]["params"] == {"page": 2}
    assert session.calls[1]["headers"]["User-Agent"] == DEFAULT_USER_AGENT
    assert client.requests_made == 2
    # robots.txt is read once per site.
    client.get(f"{SITE}/list")
    assert [call["url"] for call in session.calls].count(f"{SITE}/robots.txt") == 1


def test_waits_between_requests_to_the_same_site_only():
    client, _, clock = fetcher({
        f"{SITE}/a": Response(200, "a"), f"{SITE}/b": Response(200, "b"),
        "https://other.example/c": Response(200, "c"),
    }, delay=1.5, respect_robots=False)
    client.get(f"{SITE}/a")
    client.get(f"{SITE}/b")                 # 1.5 s after the first
    client.get("https://other.example/c")   # another site: no wait
    clock.now += 10
    client.get(f"{SITE}/a")                 # long enough ago: no wait
    assert clock.slept == [1.5]


def test_obeys_robots_txt():
    robots = "User-agent: *\nDisallow: /private/\n"
    client, session, _ = fetcher({
        f"{SITE}/robots.txt": Response(200, robots),
        f"{SITE}/public/list": Response(200, "ok"),
        f"{SITE}/private/list": Response(200, "secret"),
    })
    assert client.allowed(f"{SITE}/public/list") and not client.allowed(f"{SITE}/private/list")
    assert client.get(f"{SITE}/public/list") == "ok"
    with pytest.raises(RobotsDisallowed):
        client.get(f"{SITE}/private/list")
    assert f"{SITE}/private/list" not in [call["url"] for call in session.calls]  # never requested

    unchecked, _, _ = fetcher({f"{SITE}/private/list": Response(200, "secret")}, respect_robots=False)
    assert unchecked.get(f"{SITE}/private/list") == "secret"


@pytest.mark.parametrize("robots", [
    Response(404),                                              # no robots.txt
    Response(200, "<!DOCTYPE html><html><body>없는 페이지</body></html>"),  # an error page under 200
    requests.ConnectionError("down"),                           # could not be read at all
])
def test_a_site_without_rules_allows_everything(robots):
    client, _, _ = fetcher({f"{SITE}/robots.txt": [robots, robots], f"{SITE}/list": Response(200, "ok")}, retries=0)
    assert client.get(f"{SITE}/list") == "ok"


def test_a_refusal_is_an_answer_but_a_server_error_gets_one_more_try():
    client, session, clock = fetcher({
        f"{SITE}/gone": Response(404),
        f"{SITE}/busy": [Response(503), Response(200, "now")],
        f"{SITE}/broken": [Response(500), Response(500)],
    }, delay=1.0, respect_robots=False)
    with pytest.raises(FetchError, match="HTTP 404"):
        client.get(f"{SITE}/gone")
    assert [call["url"] for call in session.calls].count(f"{SITE}/gone") == 1

    assert client.get(f"{SITE}/busy") == "now"
    with pytest.raises(FetchError, match="HTTP 500"):
        client.get(f"{SITE}/broken")
    assert [call["url"] for call in session.calls].count(f"{SITE}/broken") == 2
    assert 2.0 in clock.slept  # the pause before a retry is twice the delay


def test_a_connection_failure_names_the_site_not_the_address():
    client, _, _ = fetcher({f"{SITE}/list": [requests.Timeout("t"), requests.Timeout("t")]},
                           respect_robots=False, delay=0)
    with pytest.raises(FetchError) as error:
        client.get(f"{SITE}/list", params={"q": "검색어"})
    assert "board.example" in str(error.value) and "검색어" not in str(error.value)


def test_user_agent_can_be_replaced(monkeypatch):
    monkeypatch.setenv("CRAWL_USER_AGENT", "my-crawler (contact@example.org)")
    client, session, _ = fetcher({f"{SITE}/list": Response(200, "ok")}, respect_robots=False)
    client.get(f"{SITE}/list")
    assert session.calls[0]["headers"]["User-Agent"] == "my-crawler (contact@example.org)"
    explicit, session, _ = fetcher({f"{SITE}/list": Response(200, "ok")}, respect_robots=False, user_agent="given")
    explicit.get(f"{SITE}/list")
    assert session.calls[0]["headers"]["User-Agent"] == "given"


def test_pages_are_decoded_as_utf8_or_cp949_and_files_stay_bytes():
    assert decode("전문연구요원".encode("utf-8")) == "전문연구요원"
    assert decode("전문연구요원".encode("cp949")) == "전문연구요원"
    assert decode(b"\xff\xfe\xfd") != ""  # never raises
    client, _, _ = fetcher({f"{SITE}/old": Response(200, "병역일터".encode("cp949")),
                            f"{SITE}/file.pdf": Response(200, b"%PDF-1.7 \xff")}, respect_robots=False)
    assert client.get(f"{SITE}/old") == "병역일터"
    assert client.get_bytes(f"{SITE}/file.pdf") == b"%PDF-1.7 \xff"


# ---------------------------------------------------------------------------
# Many sites at once: forks, a shared pace, https only, redirects
# ---------------------------------------------------------------------------

def test_fork_keeps_the_manners_and_adds_up_the_requests():
    client, _, clock = fetcher({f"{SITE}/a": Response(200, "a")}, delay=2.0, user_agent="test-agent", respect_robots=False)
    other = Session({"https://firm.example/": Response(200, "home")})
    child = client.fork(timeout=15, retries=0, https_only=True, session=other)
    assert (child.delay, child.user_agent, child.timeout, child.retries, child.https_only) == (2.0, "test-agent", 15, 0, True)
    assert child.respect_robots is False and not client.https_only
    client.get(f"{SITE}/a")
    assert child.get("https://firm.example/") == "home"
    assert other.calls[0]["headers"]["User-Agent"] == "test-agent"
    # What a run cost counts every worker's requests.
    assert (child.requests_made, client.requests_made) == (1, 2)


def test_shared_pace_waits_between_any_two_requests():
    pages = {"https://a.platform.example/x": Response(200, "a"), "https://b.platform.example/y": Response(200, "b")}
    client, _, clock = fetcher(pages, delay=1.5, respect_robots=False, shared_pace=True)
    client.get("https://a.platform.example/x")
    client.get("https://b.platform.example/y")  # another name of the same platform: it waits
    assert clock.slept == [1.5]


def test_https_only_refuses_plain_http_and_redirects_to_it():
    client, session, _ = fetcher({
        "https://firm.example/": Response(200, "home", url="http://firm.example/index.html"),
        "https://safe.example/": Response(200, "home", url="https://www.safe.example/kr/"),
        "https://www.safe.example/robots.txt": Response(404),
    }, https_only=True)
    with pytest.raises(FetchError) as refused:
        client.get("http://firm.example/")
    assert "https" in str(refused.value) and session.calls == []  # never requested
    with pytest.raises(FetchError):
        client.get("https://firm.example/")
    assert client.get_page("https://safe.example/") == ("https://www.safe.example/kr/", "home")


def test_a_redirect_to_another_site_is_checked_against_that_sites_robots():
    client, _, _ = fetcher({
        "https://firm.example/careers": Response(200, "jobs", url="https://jobs.platform.example/firm"),
        "https://jobs.platform.example/robots.txt": Response(200, "User-agent: *\nDisallow: /\n"),
        "https://firm.example/about": Response(200, "about", url="https://firm.example/kr/about"),
    })
    with pytest.raises(RobotsDisallowed):
        client.get("https://firm.example/careers")
    # The same site under another path needs no second check.
    assert client.get_page("https://firm.example/about") == ("https://firm.example/kr/about", "about")

