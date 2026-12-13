#!/usr/bin/env python3
"""Tests for the reader of the listed firms' own careers pages (`firm_analyzer.hiring.careers`).

Nothing here touches the network. A fake web hands out small pages written in the
shape of the real ones (invented firms and jobs): a homepage with its careers link,
then a careers page on each kind of platform. Covers which firms are read, finding
the careers link, the four readers, what is refused as not an open posting, the
per-site registry, and the crawl, API and CLI on top.
"""

import json
import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.core import roster  # noqa: E402
from firm_analyzer.hiring import careers, store  # noqa: E402
from firm_analyzer.hiring import crawl as hiring_crawl  # noqa: E402
from firm_analyzer.hiring.careers import CareersSource, NotOpen, Site  # noqa: E402
from firm_analyzer.hiring.model import Posting  # noqa: E402
from firm_analyzer.hiring.sources import SourceError  # noqa: E402
from firm_analyzer.utils.polite_fetch import FetchError, RobotsDisallowed  # noqa: E402
from firm_analyzer.web import app as web  # noqa: E402

TODAY = date(2026, 12, 13)


class Web:
    """Pages by address. A missing page is a failed request; `closed` hosts refuse by robots.txt."""

    def __init__(self, pages, redirects=None, closed=()):
        self.pages = dict(pages)
        self.redirects = dict(redirects or {})
        self.closed = set(closed)
        self.calls = []
        self.forks = []
        self.requests_made = 0

    def fork(self, **options):
        self.forks.append(options)
        return self

    def get(self, url, params=None):
        self.calls.append(url)
        self.requests_made += 1
        if any(host in url for host in self.closed):
            raise RobotsDisallowed(f"robots.txt 가 이 주소의 수집을 허용하지 않습니다: {url}")
        page = self.pages.get(url)
        if page is None:
            raise FetchError(f"example 가 HTTP 404 로 응답했습니다: {url}")
        return page

    def get_page(self, url):
        final = self.redirects.get(url, url)
        return final, self.get(final)


def next_data(page_props, locale=None):
    data = {"props": {"pageProps": page_props}, "query": {"locale": locale} if locale else {}}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data, ensure_ascii=False)}</script></body></html>'


def site(key="garam.example", company="가람", firms=("(주)가람 기업부설연구소",), **fields):
    return Site(key=key, company=company, homepage=f"https://{key}/", firms=list(firms), **fields)


def source(sites, **options):
    return CareersSource(sites, workers=options.pop("workers", 1), today=TODAY, **options)


# ---------------------------------------------------------------------------
# Which firms are read
# ---------------------------------------------------------------------------

@pytest.fixture
def listed(monkeypatch, tmp_path):
    """A list of five rows and a result folder with a recorded homepage for each."""
    data = tmp_path / "home" / "data"
    data.mkdir(parents=True)
    (data / "2026_전문연구요원_인원배정.csv").write_text(
        "업종구분,업체명,소재지,26년 배정인원\n"
        "중소기업,(주)가람 기업부설연구소,서울,3\n"
        "중소기업,(주)가람 제2연구소,경기,1\n"
        "중소기업,(주)나래 연구소,서울,1\n"
        "중소기업,다솜(주) 기술연구소,대전,2\n"
        "대학,한빛대학교 산학협력단 로봇연구소,부산,1\n",
        encoding="utf-8")
    monkeypatch.setattr(roster, "BASE_DIR", tmp_path / "home")
    root = tmp_path / "results"
    homepages = {
        "(주)가람 기업부설연구소": {"url": "http://www.garam.example", "confidence": "high"},
        "(주)가람 제2연구소": {"url": "https://garam.example/", "confidence": "high"},
        "(주)나래 연구소": {"url": "https://narae.example/", "confidence": "low"},
        "다솜(주) 기술연구소": {"url": "https://blog.naver.com/dasom", "confidence": "high"},
        "한빛대학교 산학협력단 로봇연구소": {"url": "https://hanbit.example/", "confidence": "high"},
    }
    for name, recorded in homepages.items():
        folder = root / "general" / name
        folder.mkdir(parents=True)
        (folder / "summary.md").write_text(f"### {name}\n", encoding="utf-8")
        (folder / "webpage.json").write_text(json.dumps(recorded), encoding="utf-8")
    return {"categories": [{"id": "general", "name": "General", "color": "#111"}], "output": {"directory": str(root)}}


def test_secure_turns_a_recorded_homepage_into_https():
    assert careers.secure("http://www.garam.example") == "https://www.garam.example/"
    assert careers.secure("garam.example/kr?lang=ko") == "https://garam.example/kr?lang=ko"
    assert careers.secure("") is None
    assert careers.secure("ftp://garam.example") is None
    assert careers.secure("홈페이지 없음") is None


def test_sites_are_one_per_company_with_a_trusted_homepage(listed):
    sites = careers.load_sites(listed)
    # Two labs share one site; the low-confidence homepage, the blog and the university are left out.
    assert [(item.key, item.company, item.homepage) for item in sites] == [
        ("garam.example", "가람", "https://www.garam.example/")]
    assert sites[0].firms == ["(주)가람 기업부설연구소", "(주)가람 제2연구소"]


def test_low_confidence_homepages_are_read_only_when_asked(listed):
    listed["hiring"] = {"careers_min_confidence": "low"}
    assert [item.key for item in careers.load_sites(listed)] == ["garam.example", "narae.example"]


def test_sites_carry_what_earlier_crawls_found(listed):
    found = careers.load_sites(listed)[0]
    found.careers_url, found.platform, found.checked_at, found.postings = "https://garam.example/jobs", "page", "2026-12-01", 2
    found.rejected = {"https://garam.example/notice/1": "2026-12-01"}
    careers.save_registry(listed, [found])
    again = careers.load_sites(listed)[0]
    assert (again.careers_url, again.platform, again.checked_at, again.postings) == (
        "https://garam.example/jobs", "page", "2026-12-01", 2)
    assert again.rejected == {"https://garam.example/notice/1": "2026-12-01"}
    assert careers.careers_pages(listed) == [{
        "firms": ["(주)가람 기업부설연구소", "(주)가람 제2연구소"], "url": "https://garam.example/jobs",
        "platform": "page", "postings": 2}]
    # A page closed to crawlers is still worth a link; one that is gone is not.
    found.error = "robots.txt 가 접근을 허용하지 않습니다"
    careers.save_registry(listed, [found])
    assert len(careers.careers_pages(listed)) == 1
    found.error = "garam.example 가 HTTP 404 로 응답했습니다"
    careers.save_registry(listed, [found])
    assert careers.careers_pages(listed) == []


def test_settings_fall_back_to_defaults():
    assert careers.settings({})["careers"] is True
    assert careers.settings({"hiring": {"careers": False, "delay_seconds": 9}}) == {
        **careers.DEFAULTS, "careers": False}


# ---------------------------------------------------------------------------
# Finding the careers page
# ---------------------------------------------------------------------------

HOME = """
<html><body>
<header><nav>
  <a href="/about">회사소개</a>
  <a href="/news/12">가람, 신입 채용 설명회 개최</a>
  <a href="/recruit/benefit">복리후생</a>
  <a href="/recruit">채용</a>
  <a href="/member/join">회원가입</a>
  <a href="https://www.linkedin.com/company/garam">LinkedIn Careers</a>
  <a href="https://www.saramin.co.kr/zf_user/company-info/view?csn=1">채용정보</a>
  <a href="/files/recruit.pdf">채용 안내서</a>
  <a href="/hr/notice">공지</a>
  <a href="/story">가람이 일하는 방식과 우리가 함께 만들고 싶은 채용 문화에 대하여 적은 긴 글</a>
</nav></header>
</body></html>
"""


def test_careers_links_are_ranked_and_other_sites_are_left_out():
    links = careers.careers_links(HOME, "https://garam.example/")
    assert [(score, url) for score, url, _ in links] == [
        (4, "https://garam.example/recruit"),
        (3, "https://garam.example/hr/notice"),
    ]


def test_a_recruiting_platform_or_a_list_of_openings_wins():
    page = ('<a href="/careers">Careers</a><a href="/careers/jobs">채용공고</a>'
            '<a href="https://garam.career.greetinghr.com/ko/home">지원하기</a>')
    links = careers.careers_links(page, "https://garam.example/")
    assert [score for score, _, _ in links] == [6, 5, 4]
    assert links[0][1] == "https://garam.career.greetinghr.com/ko/home"


def test_a_malformed_link_does_not_stop_the_page():
    assert careers.careers_links('<a href="http://[broken">채용</a><a href="/jobs">Jobs</a>', "https://garam.example/") == [
        (5, "https://garam.example/jobs", "Jobs")]


def test_platform_is_told_by_host_then_by_what_the_page_embeds():
    assert careers.platform_of("https://garam.career.greetinghr.com/ko/home") == "greetinghr"
    assert careers.platform_of("https://garam.ninehire.site/") == "ninehire"
    assert careers.platform_of("https://garam.recruiter.co.kr/career/home") == "recruiter"
    assert careers.platform_of("https://career.garam.example/", '{"careerBootInfo":{}}') == "greetinghr"
    assert careers.platform_of("https://career.garam.example/", '{"jobPostingsFallback":{}}') == "ninehire"
    assert careers.platform_of("https://garam.example/recruit", "<p>채용</p>") == "page"


# ---------------------------------------------------------------------------
# greetinghr
# ---------------------------------------------------------------------------

def opening(number, title, **fields):
    position = {
        "workspaceField": {"field": fields.get("field", "R&D")},
        "workspaceOccupation": {"occupation": fields.get("occupation", "연구")},
        "workspaceJob": {"job": fields.get("job", "AI 연구")},
        "workspacePlace": {"place": fields.get("place", "서울특별시 강남구 테헤란로 1")},
        "jobPositionCareer": {"careerType": fields.get("career", "EXPERIENCED")},
        "jobPositionEmployment": {"employmentType": fields.get("employment", "FULL_TIME_WORKER")},
    }
    return {
        "openingId": number, "title": title, "deploy": fields.get("deploy", True),
        "openDate": fields.get("opened", "2026-12-01T15:30:00.000Z"), "dueDate": fields.get("due"),
        "workspaceDivision": {"division": fields.get("division", "수시채용")},
        "openingJobPosition": {"openingJobPositions": fields.get("positions", [position])},
    }


def greeting_home(openings, locale="ko"):
    return next_data({"careerBootInfo": {}, "dehydratedState": {"queries": [
        {"queryKey": ["career", "boot"], "state": {"data": {}}},
        {"queryKey": ["openings"], "state": {"data": openings}},
    ]}}, locale)


def greeting_detail(detail, status="OPEN", **info):
    """The page of one opening. With `info` (openingId, title …) it carries what a list row does."""
    positions = info.pop("positions", opening(0, "x")["openingJobPosition"]["openingJobPositions"])
    return next_data({"dehydratedState": {"queries": [
        {"queryKey": ["career", "getOpeningById", {"openingId": 1}],
         "state": {"data": {"data": {"openingsInfo": {"status": status, "detail": detail, **info},
                                     "jobPositionSetting": {"jobPositions": positions}}}}},
    ]}})


GREETING_TEXT = """
<p><strong>가람을 소개합니다</strong></p><p>가람은 병역특례 지정업체이며 Kubernetes 로 서비스를 운영합니다.</p>
<p><strong>주요업무</strong></p><ul><li>거대 언어 모델 미세조정 연구</li><li>검색 증강 생성 파이프라인 개발</li></ul>
<p><strong>자격요건</strong></p><ul><li>석사 이상 또는 그에 준하는 경력</li><li>PyTorch 사용 경험</li></ul>
<p><strong>우대사항</strong></p><ul><li>전문연구요원 편입 또는 전직 가능자</li></ul>
<p><strong>전형절차</strong></p><ul><li>서류 - 면접</li></ul>
<p>문의: 김담당 02-555-1234 hr@garam.example</p>
"""


def test_greetinghr_openings_are_read_from_the_embedded_list():
    both = [opening(0, "x")["openingJobPosition"]["openingJobPositions"][0],
            {"jobPositionCareer": {"careerType": "NEW_COMER"}, "jobPositionEmployment": {"employmentType": "INTERN_WORKER"},
             "workspacePlace": {"place": "경기도 성남시 분당구 판교로 2"}}]
    page = greeting_home([
        opening(101, "AI Research Engineer", due="2027-01-31T14:59:59.000Z"),
        opening(102, "임베디드 개발 (신입/경력)", positions=both),
        opening(103, "S/W 엔지니어", employment="MILITARY_SERVICE_EXCEPTION", career="NOT_MATTER"),
        opening(104, "★ 인재풀 등록 (전 직무) ★"),
        opening(105, "상시 인재 등록", division="인재풀"),
        opening(106, "내려간 공고", deploy=False),
    ])
    found = careers.greetinghr_openings(page, "https://garam.career.greetinghr.com/ko/home")
    assert [item.title for item in found] == ["AI Research Engineer", "임베디드 개발 (신입/경력)", "S/W 엔지니어"]
    first, second, third = found
    assert (first.id, first.url) == ("careers:garam.career.greetinghr.com:101", "https://garam.career.greetinghr.com/ko/o/101")
    # Times are UTC on the page; the day is the Korean one.
    assert (first.posted, first.closes) == ("2026-12-02", "2027-01-31")
    assert (first.career, first.employment, first.location, first.field) == (
        "experienced", "정규직", "서울 강남구", "R&D > 연구 > AI 연구")
    assert (second.career, second.employment, second.location) == ("both", "정규직 · 인턴", "서울 강남구, 경기 성남시")
    assert (third.career, third.employment, third.senmun) == ("any", "병역특례", True)
    assert not first.senmun and first.source == "careers" and not first.detailed


def test_greetinghr_page_without_a_list_is_not_an_empty_list():
    assert careers.greetinghr_openings("<html>점검 중</html>", "https://garam.career.greetinghr.com/") is None
    assert careers.greetinghr_openings(next_data({"dehydratedState": {"queries": []}}), "https://x.example/") is None
    assert careers.greetinghr_openings(greeting_home([]), "https://garam.career.greetinghr.com/ko/home") == []


def test_greetinghr_detail_gives_sections_without_contact_details():
    posting = Posting(id="careers:h:1", source="careers", url="https://h/ko/o/1", title="AI Research Engineer", company="")
    body = careers.greetinghr_detail(greeting_detail(GREETING_TEXT), posting)
    assert posting.duties == ["거대 언어 모델 미세조정 연구", "검색 증강 생성 파이프라인 개발"]
    assert posting.requirements == ["석사 이상 또는 그에 준하는 경력", "PyTorch 사용 경험"]
    assert posting.preferred == ["전문연구요원 편입 또는 전직 가능자"]
    # Said in the posting's own requirements, so it counts; the firm's introduction alone would not.
    assert posting.senmun and posting.detailed
    assert "02-555-1234" not in body and "hr@garam.example" not in body


def test_a_firms_introduction_does_not_make_every_opening_a_senmun_one():
    posting = Posting(id="careers:h:2", source="careers", url="https://h/ko/o/2", title="마케터", company="")
    careers.greetinghr_detail(greeting_detail(
        "<p>가람은 전문연구요원 병역지정업체입니다.</p><p><strong>주요업무</strong></p><ul><li>콘텐츠 기획</li></ul>"
        "<p><strong>자격요건</strong></p><ul><li>마케팅 경력 3년</li></ul>"), posting)
    assert not posting.senmun


def test_a_single_greetinghr_opening_is_a_posting_of_its_own():
    # (`deploy` false: not on the platform's list, because the firm's own page is the list.)
    page = greeting_detail(GREETING_TEXT, openingId=77, title="AI Research Engineer", deploy=False,
                           openDate="2026-12-01T01:00:00Z", dueDate=None, workspaceDivision={"division": "수시채용"})
    posting, body = careers.greetinghr_opening(page, "https://garam.career.greetinghr.com/ko/o/77")
    assert (posting.id, posting.url) == ("careers:garam.career.greetinghr.com:77", "https://garam.career.greetinghr.com/ko/o/77")
    assert (posting.title, posting.career, posting.employment, posting.location, posting.posted) == (
        "AI Research Engineer", "experienced", "정규직", "서울 강남구", "2026-12-01")
    assert posting.duties and posting.senmun and "미세조정" in body
    with pytest.raises(NotOpen):
        careers.greetinghr_opening(page.replace('"status": "OPEN"', '"status": "CLOSE"'), "https://g.career.greetinghr.com/o/77")
    pool = greeting_detail("<p>x</p>", openingId=78, title="인재풀 등록")
    with pytest.raises(NotOpen):
        careers.greetinghr_opening(pool, "https://g.career.greetinghr.com/o/78")
    with pytest.raises(FetchError):
        careers.greetinghr_opening("<html></html>", "https://g.career.greetinghr.com/o/79")


def test_greetinghr_closed_or_changed_detail():
    posting = Posting(id="careers:h:1", source="careers", url="https://h/ko/o/1", title="t", company="")
    with pytest.raises(NotOpen):
        careers.greetinghr_detail(greeting_detail("<p>x</p>", status="CLOSE"), posting)
    with pytest.raises(FetchError):
        careers.greetinghr_detail("<html></html>", posting)


# ---------------------------------------------------------------------------
# ninehire
# ---------------------------------------------------------------------------

NINEHIRE_SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://garam.ninehire.site/</loc></url>
<url><loc>https://garam.ninehire.site/job_posting/AbC1</loc></url>
<url><loc> https://garam.ninehire.site/job_posting/AbC2 </loc></url>
<url><loc>https://garam.ninehire.site/job_posting/AbC1</loc></url>
</urlset>"""


def ninehire_page(title, status="in_progress", active=True, **fields):
    return next_data({
        "recruitment": {
            "title": title, "externalTitle": fields.get("external", title), "status": status, "jobPostingIsActive": active,
            "career": fields.get("career", {"type": "experienced", "range": {"over": 3, "below": 0}}),
            "employmentType": fields.get("employment", ["full_time"]),
            "jobLocations": [{"placeName": "본사", "addressName": "대한민국 서울특별시 서초구 강남대로 1"}],
            "reception": {"endAt": fields.get("end")}, "createdAt": "2026-11-30T16:00:00.000Z",
            "jobGroup": {"title": "개발"}, "jobTask": {"title": "백엔드"},
        },
        "jobPosting": {"content": fields.get("content", "<h3>담당업무</h3><ul><li>API 서버 개발</li></ul>"
                                                         "<h3>자격요건</h3><ul><li>Python 경력 3년 이상</li></ul>"
                                                         "<p>연락처 010-9999-8888</p>")},
    })


def test_ninehire_sitemap_lists_each_posting_once():
    assert careers.ninehire_keys(NINEHIRE_SITEMAP) == [
        "https://garam.ninehire.site/job_posting/AbC1", "https://garam.ninehire.site/job_posting/AbC2"]


def test_ninehire_posting_page():
    posting, body = careers.ninehire_posting(
        ninehire_page("백엔드 엔지니어", end="2027-01-15T14:59:00.000Z"), "https://garam.ninehire.site/job_posting/AbC1")
    assert posting.id == "careers:garam.ninehire.site:AbC1"
    assert (posting.title, posting.career, posting.employment, posting.location) == (
        "백엔드 엔지니어", "experienced", "정규직", "서울 서초구")
    assert (posting.posted, posting.closes, posting.field) == ("2026-12-01", "2027-01-15", "개발 > 백엔드")
    assert (posting.duties, posting.requirements) == (["API 서버 개발"], ["Python 경력 3년 이상"])
    assert "010-9999-8888" not in body and "010-9999-8888" not in json.dumps(posting.to_dict())


def test_ninehire_list_page_gives_its_newest_postings():
    page = next_data({"jobPostingsFallback": {'@"getHomepageJobPostings",page:1': {"count": 3, "results": [
        {"addressKey": "AbC1", "status": "in_progress"}, {"addressKey": "AbC9", "status": "disabled"},
        {"addressKey": "AbC3", "status": "in_progress"}, {"status": "in_progress"},
    ]}}})
    assert careers.ninehire_listed(page, "https://career.garam.example/recruit") == [
        "https://career.garam.example/job_posting/AbC1", "https://career.garam.example/job_posting/AbC3"]
    assert careers.ninehire_listed("<html></html>", "https://career.garam.example/") == []


@pytest.mark.parametrize("page", [
    ninehire_page("닫힌 공고", status="closed"),
    ninehire_page("내려간 공고", active=False),
    ninehire_page("인재풀 등록"),
])
def test_ninehire_postings_that_are_not_open(page):
    with pytest.raises(NotOpen):
        careers.ninehire_posting(page, "https://garam.ninehire.site/job_posting/x")


def test_ninehire_page_in_another_shape_is_an_error_not_a_posting():
    with pytest.raises(FetchError):
        careers.ninehire_posting("<html></html>", "https://garam.ninehire.site/job_posting/x")


# ---------------------------------------------------------------------------
# recruiter.co.kr
# ---------------------------------------------------------------------------

def test_recruiter_sitemap_and_posting_title():
    sitemap = ("<urlset><url><loc>https://garam.recruiter.co.kr/career/home</loc></url>"
               "<url><loc>https://garam.recruiter.co.kr/career/jobs/5012</loc></url></urlset>")
    assert careers.recruiter_jobs(sitemap) == ["https://garam.recruiter.co.kr/career/jobs/5012"]
    posting = careers.recruiter_posting("<head><title>가람 채용 | [가람] 2027년 연구직 &amp; 개발직 신입 채용</title></head>",
                                        "https://garam.recruiter.co.kr/career/jobs/5012")
    assert (posting.id, posting.title) == ("careers:garam.recruiter.co.kr:5012", "[가람] 2027년 연구직 & 개발직 신입 채용")
    assert posting.detailed  # nothing more can be read from this platform's pages


def test_recruiter_talent_pool_and_bare_pages():
    with pytest.raises(NotOpen):
        careers.recruiter_posting("<title>가람 채용 | '27년 인재Pool 등록</title>", "https://g.recruiter.co.kr/career/jobs/1")
    with pytest.raises(FetchError):
        careers.recruiter_posting("<title>가람 채용 사이트</title>", "https://g.recruiter.co.kr/career/jobs/1")


# ---------------------------------------------------------------------------
# Any other page
# ---------------------------------------------------------------------------

OWN_PAGE = """
<html><body>
<header><nav><a href="/recruit/engineer-intro">엔지니어 직무 소개</a></nav></header>
<main>
  <a href="/recruit/11"><span>연구개발</span><strong>영상처리 알고리즘 연구원 (신입/경력)</strong><em>~ 2027.01.15</em></a>
  <a href="/recruit/12">펌웨어 개발자 모집 [마감]</a>
  <a href="/recruit/13">2025년 하반기 연구원 공개채용</a>
  <a href="/recruit/14">품질 엔지니어 채용 (2026.11.01 ~ 2026.11.30)</a>
  <a href="/recruit/15">2027년 상반기 SW 엔지니어 채용</a>
  <a href="/recruit/process">채용 절차 안내</a>
  <a href="/recruit/talent">인재풀 등록 (연구원 상시)</a>
  <a href="https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=1">회로설계 엔지니어 채용</a>
  <a href="/files/jd.pdf">회로설계 엔지니어 직무기술서</a>
  <a href="/recruit">채용 공고 전체 보기</a>
  <a href="/blog/7">[인터뷰] 3년차 엔지니어가 말하는 가람</a>
</main>
<footer><a href="/recruit/99">백엔드 개발자 채용</a></footer>
</body></html>
"""


def test_job_links_keep_what_reads_like_an_open_job():
    links = careers.job_links(OWN_PAGE, "https://garam.example/recruit", TODAY)
    assert [url for url, _ in links] == ["https://garam.example/recruit/11", "https://garam.example/recruit/15"]
    assert links[0][1] == ["연구개발", "영상처리 알고리즘 연구원 (신입/경력)", "~ 2027.01.15"]


OWN_POSTING = """
<html><head><title>영상처리 알고리즘 연구원 (신입/경력) | 가람</title></head><body>
<nav><a href="/">홈</a></nav>
<h1>영상처리 알고리즘 연구원 (신입/경력)</h1>
<p>등록일 2026-12-01</p>
<p>접수기간 2026.12.01 ~ 2027.01.15</p>
<p>근무지: 대전광역시 유성구 테크노로 1</p>
<h3>담당업무</h3><ul><li>검사 장비용 영상처리 알고리즘 개발</li></ul>
<h3>자격요건</h3><ul><li>관련 전공 석사 이상</li><li>C++ 사용 가능자</li></ul>
<h3>우대사항</h3><ul><li>전문연구요원 지원 가능</li></ul>
<h3>전형절차</h3><p>서류 → 면접</p>
<p>담당자 042-111-2222 recruit@garam.example</p>
</body></html>
"""


def test_a_page_with_the_headings_of_a_posting_becomes_one():
    pieces = ["연구개발", "영상처리 알고리즘 연구원 (신입/경력)", "~ 2027.01.15"]
    posting, body = careers.page_posting(OWN_POSTING, "https://garam.example/recruit/11", pieces, TODAY)
    assert posting.title == "영상처리 알고리즘 연구원 (신입/경력)"
    assert (posting.posted, posting.closes, posting.location) == ("2026-12-01", "2027-01-15", "대전 유성구")
    assert posting.duties == ["검사 장비용 영상처리 알고리즘 개발"]
    assert posting.requirements == ["관련 전공 석사 이상", "C++ 사용 가능자"]
    assert posting.senmun and posting.detailed
    assert posting.id.startswith("careers:garam.example:") and len(posting.id.rsplit(":", 1)[1]) == 10
    assert "042-111-2222" not in body and "recruit@garam.example" not in body
    # The same address always gives the same id.
    assert careers.page_posting(OWN_POSTING, "https://garam.example/recruit/11", pieces, TODAY)[0].id == posting.id


@pytest.mark.parametrize("page", [
    "<h1>가람의 일하는 방식</h1><p>우리는 이렇게 일합니다.</p><h3>복리후생</h3><p>식대 지원</p>",  # not a posting
    OWN_POSTING.replace("<h1>", "<p>본 공고는 마감되었습니다.</p><h1>"),
    OWN_POSTING.replace("2027.01.15", "2026.12.10"),  # the deadline has passed
    OWN_POSTING.replace("<p>접수기간 2026.12.01 ~ 2027.01.15</p>", "").replace("2026-12-01", "2025-06-01"),  # stale
])
def test_pages_that_are_not_open_postings_are_refused(page):
    with pytest.raises(NotOpen):
        careers.page_posting(page, "https://garam.example/recruit/11", ["영상처리 알고리즘 연구원"], TODAY)


def test_a_posting_whose_body_is_a_picture_counts_by_its_open_deadline():
    page = ("<nav><a href='/about'>회사소개</a></nav><h2>연구소 연구원 채용</h2>"
            "<p>모집기간 : 2026-12-01 ~ 2026-12-20</p><img src='/files/notice.png'>")
    posting, _ = careers.page_posting(page, "https://garam.example/recruit?idx=5", ["연구소 연구원 채용"], TODAY)
    assert (posting.title, posting.closes, posting.duties) == ("연구소 연구원 채용", "2026-12-20", [])
    with pytest.raises(NotOpen):  # the same page once the deadline is gone or has passed
        careers.page_posting(page.replace("2026-12-20", "2026-12-05"), "https://garam.example/recruit?idx=5", ["연구원 채용"], TODAY)
    with pytest.raises(NotOpen):
        careers.page_posting(page.replace("<p>모집기간 : 2026-12-01 ~ 2026-12-20</p>", ""), "https://garam.example/r", ["연구원 채용"], TODAY)


def test_job_posting_markup_is_enough_without_headings():
    page = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",'
            '"title":"Robotics Engineer"}</script><h1>Robotics Engineer</h1><p>Build robots with us.</p>')
    posting, _ = careers.page_posting(page, "https://garam.example/jobs/robotics", ["Robotics Engineer", "Seoul"], TODAY)
    assert posting.title == "Robotics Engineer" and posting.closes is None


@pytest.mark.parametrize("title", [
    "★ 인재풀 등록 (전 직무) ★", "'27년 인재Pool 등록", "커피챗 신청", "Employee Referral Program",
    "[추천채용] 가람 임직원 추천 채용", "[상시채용] 가람 인재 상시 채용",
])
def test_standing_invitations_are_not_openings(title):
    assert careers.TALENT_POOL.search(title)


@pytest.mark.parametrize("title", ["상시채용", "2026년 12월 수시채용 [각 부문별]", "AI 연구원 (상시)"])
def test_always_open_jobs_are_openings(title):
    assert not careers.TALENT_POOL.search(title)


def test_other_pages_of_a_careers_site_that_may_hold_the_list():
    page = ('<a href="/ko">logo</a><a href="/ko/position">채용 중인 직무</a><a href="/ko/culture">문화와 혜택</a>'
            '<a href="/ko/o/12">AI 엔지니어</a><a href="https://blog.garam.example/jobs">블로그</a>'
            '<a href="/ko/guide#apply">채용 공고 보러가기 →</a><a href="/ko/home">홈</a>')
    assert careers.list_pages(page, "https://careers.garam.example/ko/home") == [
        "https://careers.garam.example/ko/position", "https://careers.garam.example/ko/guide"]


def test_title_comes_from_the_posting_page_only_when_the_link_agrees():
    assert careers.pick_title(["R&D", "광학 설계 엔지니어", "서울"], ["광학 설계 엔지니어 | 가람 채용"]) == "광학 설계 엔지니어"
    # The page's title is the site's name: the link's own job-like piece is used.
    assert careers.pick_title(["R&D", "광학 설계 엔지니어", "서울"], ["가람 채용"]) == "광학 설계 엔지니어"
    assert careers.pick_title(["Join our team today"], []) == "Join our team today"
    # A card with its category first: the longest job-like piece is the job's name.
    assert careers.pick_title(["Engineering", "자율주행 로봇 SW 개발자 (전문연구요원 가능)", "서울"], ["가람"]) == (
        "자율주행 로봇 SW 개발자 (전문연구요원 가능)")


def test_a_careers_page_that_sends_visitors_to_a_platform():
    assert careers.platform_link('<a href="https://garam.ninehire.site/recruit">공고</a>', "https://garam.example/") == (
        "https://garam.ninehire.site/recruit")
    assert careers.platform_link('<a href="/jobs">Jobs</a>', "https://garam.example/") is None
    # The platform's own site ("Powered by …" in a footer) is not a firm's careers site.
    footer = '<a href="https://www.greetinghr.com/?utm_source=career_page">Powered by Greeting</a>'
    assert careers.platform_link(footer, "https://garam.example/") is None
    assert careers.careers_links(footer.replace("Powered by Greeting", "채용"), "https://garam.example/") == []
    # Links to single openings are a list of openings, not a careers site to go to.
    page = ('<a href="http://garam.career.greetinghr.com/ko/o/77">AI 엔지니어</a>'
            '<a href="https://garam.career.greetinghr.com/o/78">백엔드</a>'
            '<a href="https://garam.ninehire.site/job_posting/AbC1">기구 설계</a>')
    assert careers.platform_link(page, "https://garam.example/recruit") is None
    assert careers.linked_platform(page, "https://garam.example/recruit") == "greetinghr"
    assert careers.opening_links(page, "https://garam.example/recruit", "greetinghr") == [
        "https://garam.career.greetinghr.com/ko/o/77", "https://garam.career.greetinghr.com/o/78"]
    assert careers.opening_links(page, "https://garam.example/recruit", "ninehire") == [
        "https://garam.ninehire.site/job_posting/AbC1"]
    assert careers.linked_platform('<a href="/jobs/1">연구원</a>', "https://garam.example/") is None
    assert careers.listing_link('<a href="/recruit/list">채용공고 보러가기</a>', "https://garam.example/recruit") == (
        "https://garam.example/recruit/list")
    assert careers.listing_link('<a href="/recruit">채용공고</a>', "https://garam.example/recruit") is None


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("parts,expected", [
    (["AI 연구원 (전문연구요원 가능)"], True),
    (["S/W 개발", "전문연 지원 가능"], True),
    (["병역특례 모집"], True),
    (["병역특례(산업기능요원) 모집"], False),
    (["산업기능요원 및 전문연구요원 모집"], True),
    (["백엔드 개발자", "전문연구요원 지원 불가"], False),
    (["백엔드 개발자"], False),
])
def test_is_senmun(parts, expected):
    assert careers.is_senmun(*parts) is expected


@pytest.mark.parametrize("title,expected", [
    ("Product Manager (경력/신입)", "both"), ("[경력] 보안관제", "experienced"), ("Senior Backend Engineer", "experienced"),
    ("Sr. Calibration Engineer", "experienced"), ("[MS/PhD Intern] AI Engineer", "new"), ("연구원 인턴", "new"),
    ("AI Engineer", None), ("경력무관 연구원", None),
])
def test_career_from_a_title(title, expected):
    assert careers.title_career(title) == expected


def test_location_from_a_workplace_line_or_the_line_below():
    assert careers.find_location(["근무지: 경기도 성남시 분당구 판교역로 1"]) == "경기 성남시"
    assert careers.find_location(["근무 장소", "서울특별시 관악구 관악로 1"]) == "서울 관악구"
    assert careers.find_location(["Location", "Remote"]) is None
    assert careers.find_location(["본사는 서울특별시 강남구에 있습니다"]) is None


def test_times_become_korean_days():
    assert careers.kst_day("2026-12-01T15:30:00.000Z") == "2026-12-02"
    assert careers.kst_day("2026-12-01T10:00:00+09:00") == "2026-12-01"
    assert careers.kst_day("2026-12-01") == "2026-12-01"
    assert careers.kst_day(None) is None and careers.kst_day("soon") is None


# ---------------------------------------------------------------------------
# The source: discovery, the readers and the registry together
# ---------------------------------------------------------------------------

def greeting_web():
    home = "https://garam.career.greetinghr.com/ko/home"
    return {
        "https://garam.example/": '<a href="https://garam.career.greetinghr.com/ko/home">채용</a>',
        home: greeting_home([opening(101, "AI Research Engineer"), opening(102, "닫힌 공고")]),
        "https://garam.career.greetinghr.com/ko/o/101": greeting_detail(GREETING_TEXT),
        "https://garam.career.greetinghr.com/ko/o/102": greeting_detail("<p>x</p>", status="CLOSE"),
    }


def test_source_finds_the_careers_page_and_reads_it():
    garam = site()
    careers_source = source([garam])
    net = Web(greeting_web())
    careers_source.prepare({})
    lines = []
    found = careers_source.list(net, lines.append)

    assert [item.title for item in found] == ["AI Research Engineer"]  # the closed one is dropped
    posting = found[0]
    assert (posting.company, posting.firms) == ("가람", ["(주)가람 기업부설연구소"])
    assert posting.duties and posting.detailed and posting.career == "experienced"
    assert (garam.careers_url, garam.platform, garam.checked_at, garam.error, garam.postings) == (
        "https://garam.career.greetinghr.com/ko/home", "greetinghr", "2026-12-13", None, 1)
    # The text was read while listing; `detail` hands it over without another request.
    before = net.requests_made
    assert "미세조정" in careers_source.detail(net, posting)
    assert net.requests_made == before
    assert any("가람 · 그리팅 (greetinghr) · 공고 1건" in line for line in lines)
    # Every site is read with a connection of its own that refuses plain http.
    assert net.forks and all(options["https_only"] and options["retries"] == 0 for options in net.forks)
    assert careers_source.summary() == {"sites": 1, "with_careers_page": 1, "with_postings": 1, "unreachable": 0,
                                        "platforms": {"greetinghr": 1}}


def test_a_platform_is_read_at_one_shared_pace():
    careers_source = source([site(careers_url="https://garam.career.greetinghr.com/ko/home", platform="greetinghr",
                                  checked_at="2026-12-10"),
                             site("narae.example", "나래", ["(주)나래 연구소"], careers_url="https://narae.example/jobs",
                                  platform="page", checked_at="2026-12-10")])
    net = Web({**greeting_web(), "https://narae.example/jobs": "<p>현재 채용 중인 공고가 없습니다</p>"})
    careers_source.prepare({})
    careers_source.list(net)
    assert sorted(options["shared_pace"] for options in net.forks) == [False, True]


def test_known_postings_are_not_read_again_and_the_homepage_is_trusted_for_a_month():
    garam = site()
    net = Web(greeting_web())
    first = source([garam])
    first.prepare({})
    known = {posting.id: posting for posting in first.list(net)}

    net.calls.clear()
    second = source([garam])
    second.prepare(known)
    again = second.list(net)
    assert net.calls == ["https://garam.career.greetinghr.com/ko/home", "https://garam.career.greetinghr.com/ko/o/102"]
    assert [item.title for item in again] == ["AI Research Engineer"] and again[0].duties

    net.calls.clear()
    third = source([garam])
    third.prepare(known, refresh=True)
    third.list(net)
    assert "https://garam.career.greetinghr.com/ko/o/101" in net.calls

    net.calls.clear()
    fourth = source([garam])
    fourth.prepare(known, rediscover=True)
    fourth.list(net)
    assert net.calls[0] == "https://garam.example/"


def test_firms_without_a_careers_link_are_looked_at_again_after_a_month():
    quiet = site(checked_at="2026-12-01")
    net = Web({"https://garam.example/": "<p>회사소개</p>"})
    careers_source = source([quiet])
    careers_source.prepare({})
    assert careers_source.list(net) == [] and net.calls == []
    quiet.checked_at = "2026-11-01"
    careers_source.list(net)
    assert net.calls == ["https://garam.example/"] and quiet.checked_at == "2026-12-13" and quiet.careers_url is None


def test_ninehire_site_is_read_through_its_sitemap_and_closed_postings_are_remembered():
    garam = site()
    net = Web({
        "https://garam.example/": '<a href="https://garam.ninehire.site/">Careers</a>',
        "https://garam.ninehire.site/": next_data({"jobPostingsFallback": {}}),
        "https://garam.ninehire.site/sitemap.xml": NINEHIRE_SITEMAP,
        "https://garam.ninehire.site/job_posting/AbC1": ninehire_page("백엔드 엔지니어"),
        "https://garam.ninehire.site/job_posting/AbC2": ninehire_page("닫힌 공고", status="closed"),
    })
    careers_source = source([garam])
    careers_source.prepare({})
    found = careers_source.list(net)
    assert [(item.title, item.company) for item in found] == [("백엔드 엔지니어", "가람")]
    assert garam.platform == "ninehire" and garam.rejected == {"https://garam.ninehire.site/job_posting/AbC2": "2026-12-13"}

    net.calls.clear()
    careers_source.prepare({found[0].id: found[0]})
    assert [item.title for item in careers_source.list(net)] == ["백엔드 엔지니어"]
    # Neither the stored posting nor the closed one is opened again.
    assert net.calls == ["https://garam.ninehire.site/", "https://garam.ninehire.site/sitemap.xml"]


def test_recruiter_site_gives_titles():
    garam = site()
    net = Web({
        "https://garam.example/": '<a href="https://garam.recruiter.co.kr/career/home">채용</a>',
        "https://garam.recruiter.co.kr/career/home": "<title>가람 채용</title>",
        "https://garam.recruiter.co.kr/app/seo/sitemap.xml":
            "<urlset><url><loc>https://garam.recruiter.co.kr/career/jobs/5012</loc></url></urlset>",
        "https://garam.recruiter.co.kr/career/jobs/5012": "<title>가람 채용 | [경력] 회로설계 연구원</title>",
    })
    careers_source = source([garam])
    careers_source.prepare({})
    found = careers_source.list(net)
    assert [(item.title, item.career, item.detailed) for item in found] == [("[경력] 회로설계 연구원", "experienced", True)]
    assert careers_source.detail(net, found[0]) == ""


def own_web():
    return {
        "https://garam.example/": '<nav><a href="/recruit">채용</a></nav>',
        "https://garam.example/recruit": OWN_PAGE,
        "https://garam.example/recruit/11": OWN_POSTING,
        "https://garam.example/recruit/15": "<h1>2027년 상반기 SW 엔지니어 채용</h1><p>준비 중입니다.</p>",
    }


def test_own_page_keeps_only_links_that_lead_to_a_posting():
    garam = site()
    net = Web(own_web())
    careers_source = source([garam])
    careers_source.prepare({})
    found = careers_source.list(net)
    assert [(item.title, item.career, item.closes) for item in found] == [
        ("영상처리 알고리즘 연구원 (신입/경력)", "both", "2027-01-15")]
    assert garam.platform == "page" and garam.rejected == {"https://garam.example/recruit/15": "2026-12-13"}

    # The next crawl opens neither the stored posting nor the link that was not one.
    net.calls.clear()
    careers_source.prepare({found[0].id: found[0]})
    assert len(careers_source.list(net)) == 1
    assert net.calls == ["https://garam.example/recruit"]

    # A link refused a month ago is tried again.
    garam.rejected = {"https://garam.example/recruit/15": "2026-11-01"}
    net.calls.clear()
    careers_source.list(net)
    assert "https://garam.example/recruit/15" in net.calls


def test_a_careers_page_follows_on_to_its_list_of_openings():
    garam = site()
    pages = own_web()
    pages["https://garam.example/recruit"] = '<main><p>함께 일해요</p><a href="/recruit/list">채용공고 보러가기</a></main>'
    pages["https://garam.example/recruit/list"] = OWN_PAGE
    careers_source = source([garam])
    careers_source.prepare({})
    assert len(careers_source.list(Web(pages))) == 1
    assert garam.careers_url == "https://garam.example/recruit/list"


def test_own_page_whose_openings_live_on_a_platform_is_read_there():
    garam = site()
    careers_source = source([garam])
    net = Web({
        "https://garam.example/": '<a href="/careers">Careers</a>',
        "https://garam.example/careers": '<main><a href="https://career.garam.example/ko/o/101">AI Research Engineer 채용</a></main>',
        # A firm's own domain served by the platform: only the page itself shows it.
        "https://career.garam.example/ko/o/101": greeting_detail(GREETING_TEXT).replace("</body>", '{"careerBootInfo":1}</body>'),
        "https://career.garam.example/": greeting_home([opening(101, "AI Research Engineer")]),
    })
    careers_source.prepare({})
    found = careers_source.list(net)
    assert [(item.title, item.url) for item in found] == [("AI Research Engineer", "https://career.garam.example/ko/o/101")]
    assert (garam.platform, garam.careers_url) == ("greetinghr", "https://career.garam.example/")
    # The platform's pages were read by a connection with the platform's shared pace.
    assert net.forks[-1]["shared_pace"] is True


def test_own_page_that_lists_platform_openings_one_by_one():
    garam = site()
    opened = dict(openingId=77, title="AI Research Engineer", deploy=True, openDate="2026-12-01T01:00:00Z")
    net = Web({
        "https://garam.example/": '<a href="/careers">Careers</a>',
        "https://garam.example/careers": (
            '<main><a href="https://garam.career.greetinghr.com/ko/o/77">AI Research Engineer</a>'
            '<a href="https://garam.career.greetinghr.com/ko/o/78">닫힌 공고</a></main>'),
        "https://garam.career.greetinghr.com/ko/o/77": greeting_detail(GREETING_TEXT, **opened),
        "https://garam.career.greetinghr.com/ko/o/78": greeting_detail("<p>x</p>", status="CLOSE", openingId=78, title="닫힌 공고"),
    })
    careers_source = source([garam])
    careers_source.prepare({})
    found = careers_source.list(net)
    assert [(item.title, item.company, item.career) for item in found] == [("AI Research Engineer", "가람", "experienced")]
    # The firm's own page stays the list; the openings are read in the platform's turn.
    assert (garam.careers_url, garam.platform) == ("https://garam.example/careers", "greetinghr")
    assert net.forks[-1]["shared_pace"] is True
    assert garam.rejected == {"https://garam.career.greetinghr.com/ko/o/78": "2026-12-13"}
    assert "미세조정" in careers_source.detail(net, found[0])


def test_a_homepage_that_is_the_careers_site_itself():
    garam = site()
    net = Web({
        "https://garam.example/": greeting_home([opening(101, "AI Research Engineer")]).replace(
            "</body>", '<a href="https://www.greetinghr.com/?utm_source=career_page">Powered by Greeting</a></body>'),
        "https://garam.example/ko/o/101": greeting_detail(GREETING_TEXT),
    })
    careers_source = source([garam])
    careers_source.prepare({})
    found = careers_source.list(net)
    assert [item.url for item in found] == ["https://garam.example/ko/o/101"]
    assert (garam.careers_url, garam.platform) == ("https://garam.example/", "greetinghr")
    assert net.calls.count("https://garam.example/") == 1  # the page read for discovery is the list


def test_greetinghr_list_on_another_page_of_the_site():
    home = "https://garam.career.greetinghr.com/ko/home"
    garam = site(careers_url=home, platform="greetinghr", checked_at="2026-12-10")
    net = Web({
        home: greeting_home([]).replace("</body>", '<a href="/ko/culture">문화와 혜택</a><a href="/ko/position">채용 중인 직무</a></body>'),
        "https://garam.career.greetinghr.com/ko/position": greeting_home([opening(101, "AI Research Engineer")]),
        "https://garam.career.greetinghr.com/ko/o/101": greeting_detail(GREETING_TEXT),
    })
    careers_source = source([garam])
    careers_source.prepare({})
    assert [item.title for item in careers_source.list(net)] == ["AI Research Engineer"]
    assert garam.careers_url == "https://garam.career.greetinghr.com/ko/position"  # read directly next time
    assert "https://garam.career.greetinghr.com/ko/culture" not in net.calls

    # A site with no opening at all stays an empty list, not an error.
    empty = site(careers_url=home, platform="greetinghr", checked_at="2026-12-10")
    careers_source = source([empty])
    careers_source.prepare({})
    assert careers_source.list(Web({home: greeting_home([])})) == [] and empty.error is None


def test_a_renamed_platform_page_falls_back_to_the_sites_front_page():
    garam = site(careers_url="https://garam.career.greetinghr.com/home", platform="greetinghr", checked_at="2026-12-10")
    net = Web({
        "https://garam.career.greetinghr.com/ko/intro": greeting_home([opening(101, "AI Research Engineer")]),
        "https://garam.career.greetinghr.com/ko/o/101": greeting_detail(GREETING_TEXT),
    }, redirects={"https://garam.career.greetinghr.com/": "https://garam.career.greetinghr.com/ko/intro"})
    careers_source = source([garam])
    careers_source.prepare({})
    assert len(careers_source.list(net)) == 1
    assert garam.careers_url == "https://garam.career.greetinghr.com/ko/intro" and garam.error is None


def test_ninehire_site_whose_sitemap_lists_no_posting_uses_its_list_page():
    garam = site(careers_url="https://career.garam.example/recruit", platform="ninehire", checked_at="2026-12-10")
    listed = next_data({"jobPostingsFallback": {"k": {"count": 1, "results": [{"addressKey": "AbC1", "status": "in_progress"}]}}})
    net = Web({
        "https://career.garam.example/recruit": listed,
        "https://career.garam.example/sitemap.xml": "<urlset><url><loc>https://career.garam.example/story</loc></url></urlset>",
        "https://career.garam.example/job_posting/AbC1": ninehire_page("백엔드 엔지니어"),
    })
    careers_source = source([garam])
    careers_source.prepare({})
    assert [item.title for item in careers_source.list(net)] == ["백엔드 엔지니어"]


def test_a_page_titled_with_the_firms_name_does_not_name_the_job():
    garam = site(company="데이터가람")
    pages = own_web()
    pages["https://garam.example/recruit"] = (
        '<main><a href="/recruit/11"><span>데이터가람</span><span>백엔드 엔지니어 채용</span></a>'
        '<a href="/recruit/12"><span>데이터가람 엔지니어링</span></a></main>')
    named_by_firm = OWN_POSTING.replace("영상처리 알고리즘 연구원 (신입/경력)", "데이터가람")
    pages["https://garam.example/recruit/11"] = named_by_firm
    pages["https://garam.example/recruit/12"] = named_by_firm.replace("<h1>데이터가람</h1>", "<h1>데이터가람 엔지니어링</h1>")
    careers_source = source([garam])
    careers_source.prepare({})
    found = careers_source.list(Web(pages))
    # The link's own job words are the title; nothing is shown under the firm's name alone.
    assert [item.title for item in found] == ["백엔드 엔지니어 채용", "데이터가람 엔지니어링"]
    assert careers.pick_title(["데이터가람", "채용"], ["데이터가람"], "데이터가람") == "데이터가람 채용"


def test_a_site_that_fails_keeps_its_stored_postings():
    garam = site(careers_url="https://garam.career.greetinghr.com/ko/home", platform="greetinghr", checked_at="2026-12-10")
    stored = Posting(id="careers:garam.career.greetinghr.com:101", source="careers", url="u", title="AI Research Engineer",
                     company="가람", firms=["(주)가람 기업부설연구소"], detailed=True, duties=["x"])
    gone = Posting(id="careers:garam.career.greetinghr.com:9", source="careers", url="u", title="마감", company="가람",
                   firms=["(주)가람 기업부설연구소"], open=False)
    careers_source = source([garam])
    careers_source.prepare({stored.id: stored, gone.id: gone})
    found = careers_source.list(Web({}))
    assert [item.id for item in found] == [stored.id] and garam.error == "HTTP 404"
    assert garam.careers_url  # the link is kept: the page may be back tomorrow


def test_robots_rules_close_a_site_and_a_dead_homepage_keeps_the_known_link():
    refused = site("narae.example", "나래", ["(주)나래 연구소"])
    known = site(careers_url="https://garam.example/recruit", platform="page", checked_at="2026-10-01", error="HTTP 500")
    careers_source = source([refused, known])
    careers_source.prepare({})
    net = Web({"https://garam.example/recruit": "<p>채용 중인 공고가 없습니다</p>"}, closed={"narae.example"})
    assert careers_source.list(net) == []
    assert (refused.error, refused.careers_url) == ("robots.txt", None)
    # The homepage did not answer today; the careers link found in October is still read.
    assert known.careers_url == "https://garam.example/recruit" and known.error is None
    assert "https://garam.example/recruit" in net.calls
    assert careers_source.summary()["unreachable"] == 1


def test_no_connection_is_a_failed_source_not_a_list_of_closed_postings():
    sites = [site(f"firm{number}.example", f"회사{number}", [f"회사{number} 연구소"]) for number in range(6)]
    careers_source = source(sites)
    careers_source.prepare({})
    with pytest.raises(SourceError):
        careers_source.list(Web({}))


def test_trial_run_reads_some_sites_and_keeps_the_rest():
    garam = site()
    narae = site("narae.example", "나래", ["(주)나래 연구소"], careers_url="https://narae.example/jobs", platform="page")
    stored = Posting(id="careers:narae.example:abc", source="careers", url="u", title="연구원", company="나래",
                     firms=["(주)나래 연구소"], detailed=True)
    careers_source = source([garam, narae])
    careers_source.prepare({stored.id: stored}, limit=1)
    net = Web(greeting_web())
    found = careers_source.list(net)
    assert sorted(item.title for item in found) == ["AI Research Engineer", "연구원"]
    assert not any("narae.example" in url for url in net.calls)
    assert careers_source.summary()["sites"] == 1


def test_two_sites_of_one_company_give_each_posting_once():
    first = site()
    second = site("garam-lab.example", "가람", ["(주)가람 제2연구소"])
    pages = greeting_web()
    pages["https://garam-lab.example/"] = pages["https://garam.example/"]
    careers_source = source([first, second])
    careers_source.prepare({})
    found = careers_source.list(Web(pages))
    assert len(found) == 1 and found[0].firms == ["(주)가람 기업부설연구소", "(주)가람 제2연구소"]


def test_sites_are_read_in_parallel_with_the_same_result():
    sites = [site(f"firm{number}.example", f"회사{number}", [f"회사{number} 연구소"]) for number in range(12)]
    pages = {}
    for number in range(12):
        host = f"firm{number}.example"
        pages[f"https://{host}/"] = '<nav><a href="/recruit">채용</a></nav>'
        pages[f"https://{host}/recruit"] = OWN_PAGE
        pages[f"https://{host}/recruit/11"] = OWN_POSTING
    careers_source = CareersSource(sites, workers=4, today=TODAY)
    careers_source.prepare({})
    found = careers_source.list(Web(pages))
    assert sorted(item.company for item in found) == sorted(f"회사{number}" for number in range(12))
    assert all(careers_source.detail(None, item) for item in found)


def test_dry_run_reads_no_posting_page():
    garam = site()
    net = Web(greeting_web())
    careers_source = source([garam])
    careers_source.prepare({}, read_pages=False)
    found = careers_source.list(net)
    # greetinghr lists its openings on one page, so they are known without opening each.
    assert [item.title for item in found] == ["AI Research Engineer", "닫힌 공고"]
    assert not any("/o/" in url for url in net.calls)


# ---------------------------------------------------------------------------
# The crawl, the API and the CLI on top
# ---------------------------------------------------------------------------

@pytest.fixture
def crawl_config(monkeypatch, listed):
    monkeypatch.setattr(hiring_crawl, "load_aliases", lambda: {})
    return listed


def crawl(config, net, **options):
    own_pages = CareersSource(careers.load_sites(config), workers=1, today=TODAY)
    return hiring_crawl.crawl(config, [own_pages], net, progress=lambda line: None, **options)


def test_crawl_stores_labelled_postings_and_the_registry(crawl_config):
    pages = {key.replace("https://garam.example/", "https://www.garam.example/"): page for key, page in greeting_web().items()}
    result = crawl(crawl_config, Web(pages))
    report = result["report"]
    assert report["sources"]["careers"]["ok"] and report["sources"]["careers"]["kept"] == 1
    assert report["sources"]["careers"]["sites"]["with_postings"] == 1
    assert report["detail_pages"] == 1 and report["detail_failures"] == []

    posting = store.load_store(crawl_config)["postings"][0]
    assert posting["source"] == "careers" and posting["company"] == "가람" and posting["open"]
    # Both labs of the company get the posting.
    assert posting["firms"] == ["(주)가람 기업부설연구소", "(주)가람 제2연구소"]
    assert posting["role"] == "ai_data" and "PyTorch" in posting["skills"] and posting["senmun"]
    assert "02-555-1234" not in json.dumps(posting, ensure_ascii=False)

    registry = careers.load_registry(crawl_config)
    assert registry["garam.example"]["careers_url"] == "https://garam.career.greetinghr.com/ko/home"
    assert registry["garam.example"]["postings"] == 1

    # A posting that left the firm's page is kept as closed, like one that left a board.
    pages["https://garam.career.greetinghr.com/ko/home"] = greeting_home([])
    crawl(crawl_config, Web(pages))
    assert [item["open"] for item in store.load_store(crawl_config)["postings"]] == [False]


def test_dry_run_writes_neither_postings_nor_registry(crawl_config):
    pages = {key.replace("https://garam.example/", "https://www.garam.example/"): page for key, page in greeting_web().items()}
    result = crawl(crawl_config, Web(pages), dry_run=True)
    assert result["report"]["sources"]["careers"]["listed"] == 2
    assert store.load_store(crawl_config)["postings"] == []
    assert careers.load_registry(crawl_config) == {}


def test_sources_for_adds_the_careers_pages_when_there_are_sites(crawl_config):
    assert [item.id for item in hiring_crawl.sources_for(crawl_config)] == ["mma", "rndjob", "careers"]
    crawl_config["hiring"] = {"careers": False}
    assert [item.id for item in hiring_crawl.sources_for(crawl_config)] == ["mma", "rndjob"]
    crawl_config["hiring"] = {"careers": True}
    crawl_config["output"] = {"directory": str(crawl_config["output"]["directory"]) + "-empty"}
    assert [item.id for item in hiring_crawl.sources_for(crawl_config)] == ["mma", "rndjob"]


def test_api_lists_the_careers_page_of_each_firm(crawl_config, monkeypatch):
    pages = {key.replace("https://garam.example/", "https://www.garam.example/"): page for key, page in greeting_web().items()}
    crawl(crawl_config, Web(pages))
    crawl_config["app"] = {"data_source": "csv"}
    monkeypatch.setattr(web, "load_config", lambda: crawl_config)
    web.app.config["TESTING"] = True
    data = web.app.test_client().get("/api/hiring").get_json()
    assert data["careers_pages"] == [{
        "firms": [{"name": "(주)가람 기업부설연구소", "category_id": "general"},
                  {"name": "(주)가람 제2연구소", "category_id": "general"}],
        "url": "https://garam.career.greetinghr.com/ko/home", "platform": "greetinghr", "postings": 1}]
    careers_source = next(item for item in data["sources"] if item["id"] == "careers")
    assert careers_source["kept"] == 1 and careers_source["home"] is None
    assert data["postings"][0]["firms"][0] == {"name": "(주)가람 기업부설연구소", "category_id": "general"}


def test_cli_sites_lists_what_was_found(crawl_config, monkeypatch, capsys):
    monkeypatch.setattr(hiring_crawl, "load_config", lambda: crawl_config)
    assert hiring_crawl.main(["sites"]) == 1
    assert "firm-hiring crawl --source careers" in capsys.readouterr().err

    pages = {key.replace("https://garam.example/", "https://www.garam.example/"): page for key, page in greeting_web().items()}
    crawl(crawl_config, Web(pages))
    assert hiring_crawl.main(["sites"]) == 0
    out = capsys.readouterr().out
    assert "가람" in out and "그리팅 (greetinghr)" in out and "공고 1건" in out
    assert "1 of 1 homepages have a careers page; 1 with open postings read." in out
    assert hiring_crawl.main(["sites", "--missing"]) == 0
    assert "0 of 1 homepages without a careers page." in capsys.readouterr().out
