"""Postings on the listed firms' own careers pages (`firm-hiring crawl --source careers`).

The two job boards carry postings of a few dozen listed firms. Most firms hire
through their own site, so this source starts from each firm's recorded homepage
(`webpage.json` in its result folder; no search is run), finds the link to its
careers page, and reads the openings there:

    homepage  ->  careers link  ->  openings  ->  each opening's page

How the openings are read depends on where the careers page lives:

- greetinghr (`*.career.greetinghr.com` and firms' own domains served by it): the
  page embeds its list of openings as data; an opening's page embeds its text.
- ninehire (`*.ninehire.site` and own domains): the site's sitemap lists the
  postings; a posting's page embeds its fields and text.
- recruiter.co.kr: the site's SEO sitemap lists the postings; a posting's page
  gives its title.
- anything else ("page"): links on the careers page whose text reads like a job
  title. Each one is opened and kept only when the page behind it has the headings
  of a job posting and is not closed or stale. This is the least certain reader, so
  it prefers dropping a real posting to showing something that is not one.

Manners: https only (a homepage that answers only over plain http is skipped),
robots.txt of every site obeyed, one request at a time per site, and one at a time
for all sites of one hosting platform. Contact details are scrubbed as for the
boards. What was found per site is kept in `_hiring/careers_sites.json`, so a
routine crawl reads one or two pages per firm plus the pages of new postings.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import urljoin, urlsplit

from firm_analyzer.config import results_dir
from firm_analyzer.core import roster
from firm_analyzer.core.names import company_name, split_firm_name
from firm_analyzer.core.results import listed_firms, load_json
from firm_analyzer.core.roster import LISTED, firm_key
from firm_analyzer.hiring import store, text
from firm_analyzer.hiring.model import DATE, TEXT_FIELDS, Posting, parse_career, parse_date
from firm_analyzer.hiring.sources import SourceError, short_location
from firm_analyzer.utils.polite_fetch import FetchError, PoliteFetcher, RobotsDisallowed

Progress = Optional[Callable[[str], None]]

SOURCE_ID = "careers"
SITES_FILE = "careers_sites.json"
SITES_SCHEMA = 1
#: Readers, in the order `firm-hiring sources` lists them.
PLATFORMS = {
    "greetinghr": "그리팅 (greetinghr)",
    "ninehire": "나인하이어 (ninehire)",
    "recruiter": "recruiter.co.kr",
    "page": "업체 자체 페이지",
}
DEFAULTS = {
    # Read the listed firms' own careers pages as a third source.
    "careers": True,
    # Homepages recorded with less confidence than this are not read: a wrong
    # homepage would put another company's openings under the firm.
    "careers_min_confidence": "high",
    # Sites read at the same time. Each site still gets one request at a time.
    "careers_workers": 8,
    # Days before a firm's homepage is searched for its careers link again.
    "careers_recheck_days": 30,
}
#: Openings read from one firm's page, so one large company cannot fill the list.
MAX_PER_SITE = 80
#: Links tried on a page that is not on a known platform.
MAX_LINKS = 25
#: Days a link that turned out not to be an open posting is left alone.
REJECT_DAYS = 30
STALE_DAYS = 365
TIMEOUT = 20

# -- words -------------------------------------------------------------------

#: A careers link by where it leads: a firm's site on a recruiting platform. The one group
#: that matches is the platform's name. (www.greetinghr.com is the platform's own site.)
ATS_HOST = re.compile(r"\.career\.(greetinghr)\.com$|\.(ninehire)\.site$|\.(recruiter)\.co\.kr$", re.I)
#: The address of one opening on a platform, as opposed to a list of them.
OPENING_PATH = re.compile(r"/o/\d+/?$|/job_posting/[^/]+/?$|/career/jobs/\d+/?$")
#: Hosts that are somebody else's site: never read as a firm's careers page.
FOREIGN = re.compile(
    r"linkedin\.|saramin\.|jobkorea\.|wanted\.co|incruit\.|catch\.co|jumpit\.|rocketpunch\.|notion\.(?:site|so|com)"
    r"|instagram\.|facebook\.|youtube\.|youtu\.be|twitter\.|(?:^|\.)x\.com|naver\.|kakao\.|kko\.to|slack\.com|google\."
    r"|^(?:www|app|blog)\.greetinghr\.com$|^(?:www\.)?ninehire\.com$",
    re.I)
FILE_LINK = re.compile(r"\.(?:pdf|hwp|hwpx|docx?|xlsx?|pptx?|zip|png|jpe?g|gif)$", re.I)
LISTING = re.compile(
    r"채용\s*공고|채용\s*정보|모집\s*공고|진행\s*중|job\s*openings?|open\s*(?:positions?|roles?)|\bjobs?\b|\bpositions?\b"
    r"|공고\s*보|job\s*board", re.I)
CAREERS = re.compile(
    r"채용|인재\s*영입|recruit|careers?|join\s*us|work\s*with\s*us|hiring|입사\s*지원|팀에\s*합류", re.I)
SUBPAGE = re.compile(
    r"복리\s*후생|인재상|절차|전형|문의|faq|culture|문화|제도|육성|benefit|process|welfare|talent|people|인사|직무\s*소개"
    r"|how we", re.I)
NOT_CAREERS = re.compile(
    r"회원\s*가입|sign\s*up|로그인|log\s*in|개인정보|privacy|news|뉴스|보도|기사|단독|member/join|join_pattern", re.I)
CAREERS_PATH = re.compile(r"recruit|career|/jobs?\b|/hr\b|hiring|employ", re.I)

#: An anchor that reads like a job title.
ROLE = re.compile(
    r"연구원|연구직|엔지니어|개발자|개발직|디자이너|마케터|매니저|기획자|담당자|설계자|운영자|인턴|신입|경력|모집|채용"
    r"|engineer|developer|researcher|scientist|designer|manager|intern\b|analyst|architect|specialist|\blead\b"
    r"|\bPM\b|\bPO\b|\bQA\b|전문연구요원|병역특례|산업기능요원", re.I)
NOT_A_JOB = re.compile(
    r"절차|프로세스|process|문의|안내$|faq|홈페이지|사이트|확인하기|보기|보러|이동|바로가기|인재상|복리후생|benefit|culture"
    r"|문화|제도|hub|leadership|about|뉴스|news|보도|인터뷰|interview|후기|스토리|story|블로그|blog|커피챗|talk"
    r"|개인정보|privacy|이용약관|회원|로그인|login|sign|지원서|입사지원$|지원하기$|지원 →|목록|이전|다음|more|전체"
    r"|quickstart|\bdocs?\b|\bsdk\b|게시판|공고$|진행\s*중|채용\s*중", re.I)
#: Why a careers page could not be read, when it means a visitor could not open it either.
DEAD_LINK = re.compile(r"HTTP 404|HTTP 410|연결 실패|인증서")
#: Not an opening: a standing invitation to leave a résumé, a referral scheme, a chat.
TALENT_POOL = re.compile(
    r"인재\s*풀|인재\s*pool|talent\s*pool|인재\s*DB|인재\s*등록|pool\s*등록|인재\s*상시|상시\s*인재"
    r"|커피\s*챗|coffee\s*chat|referral|추천\s*채용|사내\s*추천", re.I)
CLOSED_WORD = re.compile(r"마감|종료|closed|채용\s*완료|모집\s*완료|접수\s*완료", re.I)
CLOSED_PAGE = re.compile(
    r"마감\s*되었|마감된\s*공고|모집이?\s*(?:종료|마감)\s*되|채용이?\s*(?:종료|마감|완료)\s*되|접수가?\s*(?:종료|마감)\s*되"
    r"|(?:job|position|posting) (?:is|has been) (?:closed|filled)|no longer (?:available|accepting)", re.I)
DEADLINE_LINE = re.compile(r"마감|접수\s*기[간한]|모집\s*기[간한]|지원\s*기[간한]|채용\s*기간|deadline|~", re.I)
POSTED_LINE = re.compile(r"작성일|등록일|게시일|posted\s*(?:on|date)|date\s*posted", re.I)
YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
SENMUN = re.compile(r"전문\s*연구\s*요원|전문연")
MILITARY = re.compile(r"병역\s*특례|대체\s*복무")
SENMUN_NO = re.compile(r"전문\s*연구\s*요원[^.\n]{0,12}(?:불가|제외|해당\s*없)")
TITLE_TAG = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)

PLACE_LINE = re.compile(r"근무\s*(?:지역?|장소|위치|처)|location", re.I)
SENIOR = re.compile(r"\b(?:senior|sr|staff|principal|lead|head)\b", re.I)
JUNIOR = re.compile(r"\b(?:intern|internship|entry[- ]level|new grad)\b|인턴", re.I)

NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
LD_JSON = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
SITEMAP_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)

GREETING_CAREER = {"NEW_COMER": "new", "EXPERIENCED": "experienced", "NOT_MATTER": "any"}
GREETING_EMPLOYMENT = {
    "FULL_TIME_WORKER": "정규직", "CONTRACT_WORKER": "계약직", "INTERN_WORKER": "인턴",
    "MILITARY_SERVICE_EXCEPTION": "병역특례", "FREE_LANCER": "프리랜서", "PART_TIME_WORKER": "파트타임",
}
NINEHIRE_CAREER = {"newcomer": "new", "experienced": "experienced", "irrelevant": "any"}
NINEHIRE_EMPLOYMENT = {"full_time": "정규직", "contractor": "계약직", "intern": "인턴", "freelancer": "프리랜서",
                       "part_time": "파트타임"}


class NotOpen(Exception):
    """A link that is not an open job posting: closed, stale, or something else altogether."""


class Moved(Exception):
    """A firm's page turned out to keep its openings on a recruiting platform."""


# ---------------------------------------------------------------------------
# Sites: the listed firms that have a homepage on record
# ---------------------------------------------------------------------------

@dataclass
class Site:
    #: Host of the homepage without "www.": one site per company, however many labs are listed.
    key: str
    #: The company as a posting shows it.
    company: str
    homepage: str
    #: 업체명 on the active list that this site hires for.
    firms: list = field(default_factory=list)
    #: The page openings are read from, once found, and the reader for it.
    careers_url: Optional[str] = None
    platform: Optional[str] = None
    #: Day the homepage was last searched for the careers link, and what went wrong if anything.
    checked_at: Optional[str] = None
    error: Optional[str] = None
    #: Links that were opened and were not open postings -> the day they were tried.
    rejected: dict = field(default_factory=dict)
    #: Openings found by the last crawl.
    postings: int = 0


def settings(config: Optional[dict]) -> dict:
    """The careers part of the `hiring` section of config.yml over the defaults."""
    return {**DEFAULTS, **{key: value for key, value in ((config or {}).get("hiring") or {}).items()
                           if key in DEFAULTS}}


def secure(url: str) -> Optional[str]:
    """A recorded homepage as an https address; None when it is not a web address."""
    url = (url or "").strip()
    if not url:
        return None
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or "." not in parts.netloc:
        return None
    return f"https://{parts.netloc}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")


def site_key(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def sites_path(config: dict) -> Path:
    return store.hiring_dir(config) / SITES_FILE


def load_registry(config: dict) -> dict:
    """What earlier crawls found per site, by site key; empty when there is none."""
    data = load_json(sites_path(config))
    if not isinstance(data, dict) or not isinstance(data.get("sites"), dict):
        return {}
    return data["sites"]


def load_sites(config: dict) -> list[Site]:
    """One site per company on the active list whose homepage is on record.

    Universities are left out: a university's site hires for the university, not
    for the lab on the list.
    """
    index = roster.roster_index(config)
    if index is None:
        return []
    options = settings(config)
    registry = load_registry(config)
    categories = sorted(category["id"] for category in config.get("categories", []) if category.get("id"))
    sites: dict[str, Site] = {}
    for firm in listed_firms(results_dir(config), categories, index):
        if not firm.roster or firm.roster["status"] != LISTED:
            continue
        row = index.current.get(firm_key(firm.path.name))
        recorded = load_json(firm.path / "webpage.json")
        if row is None or not isinstance(recorded, dict):
            continue
        if options["careers_min_confidence"] == "high" and recorded.get("confidence") != "high":
            continue
        homepage = secure(recorded.get("url") or "")
        listed = row["업체명"]
        if not homepage or split_firm_name(listed).academic or FOREIGN.search(urlsplit(homepage).netloc):
            continue
        key = site_key(homepage)
        site = sites.get(key)
        if site is None:
            known = registry.get(key) or {}
            site = sites[key] = Site(
                key=key, company=company_name(listed), homepage=homepage,
                careers_url=known.get("careers_url"), platform=known.get("platform"),
                checked_at=known.get("checked_at"), error=known.get("error"),
                rejected=dict(known.get("rejected") or {}), postings=int(known.get("postings") or 0),
            )
        if listed not in site.firms:
            site.firms.append(listed)
    return sorted(sites.values(), key=lambda site: site.key)


def save_registry(config: dict, sites: Iterable[Site]) -> Path:
    """Write what this crawl found per site; sites it did not read keep their entry."""
    registry = load_registry(config)
    for site in sites:
        registry[site.key] = {key: value for key, value in asdict(site).items() if key != "key"}
    path = sites_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump({"schema": SITES_SCHEMA, "sites": registry}, handle, ensure_ascii=False, indent=1)
    os.replace(temporary, path)
    return path


def careers_pages(config: dict) -> list[dict]:
    """The careers page found on each firm's homepage: `{"firms", "url", "platform", "postings"}`.

    `firms` are 업체명 as on the list when the page was found. A firm's page links to
    it whether or not openings could be read from it (a page closed to crawlers is
    still open to people), but not to one that was gone, unreachable or answered
    with a broken certificate when last read.
    """
    pages = [
        {"firms": list(entry["firms"]), "url": entry["careers_url"], "platform": entry.get("platform") or "page",
         "postings": int(entry.get("postings") or 0)}
        for entry in load_registry(config).values()
        if entry.get("careers_url") and entry.get("firms") and not DEAD_LINK.search(entry.get("error") or "")
    ]
    return sorted(pages, key=lambda page: page["url"])


# ---------------------------------------------------------------------------
# Reading pages
# ---------------------------------------------------------------------------

class Links(HTMLParser):
    """The anchors of a page (address, the text pieces inside, whether it sits in the
    site's navigation), its headings and its titles."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, list[str], bool]] = []
        self.titles: list[str] = []
        self._href: Optional[str] = None
        self._pieces: list[str] = []
        self._in_nav = False
        self._skip = 0
        self._nav = 0
        self._heading: Optional[list[str]] = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag in ("nav", "header", "footer"):
            self._nav += 1
        elif tag == "a" and attributes.get("href") is not None:
            self._href, self._pieces, self._in_nav = attributes["href"], [], self._nav > 0
            for name in ("title", "aria-label"):
                if attributes.get(name):
                    self._pieces.append(attributes[name])
        elif tag in ("h1", "title"):
            self._heading = []
        elif tag == "meta" and attributes.get("property") == "og:title" and attributes.get("content"):
            self.titles.append(" ".join(attributes["content"].split()))
        elif tag == "img" and self._href is not None and attributes.get("alt"):
            self._pieces.append(attributes["alt"])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        elif tag in ("nav", "header", "footer") and self._nav:
            self._nav -= 1
        elif tag == "a" and self._href is not None:
            pieces = [" ".join(piece.split()) for piece in self._pieces]
            self.links.append((self._href, [piece for piece in pieces if piece], self._in_nav))
            self._href = None
        elif tag in ("h1", "title") and self._heading is not None:
            heading = " ".join(" ".join(self._heading).split())
            if heading:
                self.titles.append(heading)
            self._heading = None

    def handle_data(self, data):
        if self._skip and self._heading is None:
            return
        if self._heading is not None:
            self._heading.append(data)
        if self._href is not None and not self._skip:
            self._pieces.append(data)


def parse_links(markup: str) -> Links:
    parser = Links()
    try:
        parser.feed(markup)
    except Exception:  # a page too broken for the parser still gives what it read so far
        pass
    return parser


def absolute(base: str, href: str) -> Optional[str]:
    href = (href or "").strip()
    if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
        return None
    try:
        url = urljoin(base, href).split("#")[0]
    except ValueError:
        return None
    return url if urlsplit(url).scheme in ("http", "https") else None


def platform_of(url: str, markup: str = "") -> str:
    """Which reader fits a careers page: by its host, else by what the page embeds."""
    match = ATS_HOST.search(urlsplit(url).netloc)
    if match:
        return next(name for name in match.groups() if name).lower()
    if '"careerBootInfo"' in markup:
        return "greetinghr"
    if '"jobPostingsFallback"' in markup or ('"homepageProps"' in markup and "ninehire" in markup):
        return "ninehire"
    if '"addressKey"' in markup and '"recruitment"' in markup and "ninehire" in markup:
        return "ninehire"  # one posting of a ninehire site under the firm's own domain
    return "page"


def careers_links(markup: str, base: str) -> list[tuple[int, str, str]]:
    """Links of a homepage that lead to its careers page, best first, as (score, address, text).

    6 a recruiting platform or a careers subdomain, 5 a link named like a list of
    openings, 4 a link named 채용 or Careers, 3 an address with recruit/career in
    it. Pages about benefits or the hiring process, and other people's sites, are
    not careers pages.
    """
    found: dict[str, tuple[int, str, str]] = {}
    for href, pieces, _ in parse_links(markup).links:
        url = absolute(base, href)
        label = " ".join(pieces)
        if url is None or len(label) > 30:
            continue
        parts = urlsplit(url)
        if FOREIGN.search(parts.netloc) or FILE_LINK.search(parts.path):
            continue
        if NOT_CAREERS.search(label) or NOT_CAREERS.search(url):
            continue
        if ATS_HOST.search(parts.netloc) or re.match(r"(?:career|careers|recruit|jobs)\.", parts.netloc):
            score = 6
        elif LISTING.search(label):
            score = 5
        elif SUBPAGE.search(label):
            continue
        elif CAREERS.search(label):
            score = 4
        elif CAREERS_PATH.search(parts.path):
            score = 3
        else:
            continue
        if url not in found or score > found[url][0]:
            found[url] = (score, url, label)
    return sorted(found.values(), key=lambda item: -item[0])


def kst_day(stamp: Optional[str]) -> Optional[str]:
    """An ISO time as the day it falls on in Korea."""
    if not stamp:
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return parse_date(stamp)
    if moment.tzinfo is None:
        return moment.date().isoformat()
    return moment.astimezone(store.KST).date().isoformat()


def is_senmun(*parts: str) -> bool:
    """Whether a posting says it is open to 전문연구요원.

    병역특례 alone counts unless the posting names 산업기능요원, the other kind.
    """
    joined = "\n".join(part for part in parts if part)
    if SENMUN_NO.search(joined):
        return False
    if SENMUN.search(joined):
        return True
    return bool(MILITARY.search(joined)) and "산업기능" not in joined


def title_career(title: str) -> Optional[str]:
    """신입/경력 as far as a job's name says it: "(경력/신입)", "Senior …", "… Intern"."""
    found = parse_career(title)
    if found in ("new", "experienced", "both"):
        return found
    if SENIOR.search(title):
        return "experienced"
    return "new" if JUNIOR.search(title) else None


def find_location(lines: list[str]) -> Optional[str]:
    """시·도 and 시·군·구 of the workplace, from a 근무지 line or the line under it."""
    for index, line in enumerate(lines):
        if len(line) > 80 or not PLACE_LINE.search(line):
            continue
        after = PLACE_LINE.sub("", line, count=1).strip(" :：-·|[]()")
        below = lines[index + 1] if index + 1 < len(lines) else ""
        for candidate in (after, below.strip(" :：-·|[]()")):
            place = short_location(candidate) if candidate else None
            if place:
                return place
    return None


def marks_senmun(posting: Posting) -> bool:
    """Whether a posting from a firm's page is open to 전문연구요원, by what is stored of it.

    Its title, or its own 자격요건 or 우대사항, says so, or the platform lists its 고용형태
    as 병역특례 (and the title does not say 산업기능요원). The rest of the page does not
    count: a firm's introduction says it is a 병역지정업체 under every opening, the
    marketing ones included.
    """
    if is_senmun(posting.title) or is_senmun(*posting.requirements, *posting.preferred):
        return True
    return "병역특례" in (posting.employment or "") and "산업기능" not in posting.title


def fill_text(posting: Posting, lines: list[str]) -> str:
    """Put a posting's 담당업무, 자격요건 and 우대사항 on it; returns the whole text for labelling."""
    sections = text.split_sections(lines)
    posting.duties, posting.requirements, posting.preferred = (
        sections["duties"], sections["requirements"], sections["preferred"])
    posting.detailed = True
    posting.senmun = marks_senmun(posting)
    return "\n".join(text.scrub(line) for line in lines)


def next_data(markup: str) -> Optional[dict]:
    match = NEXT_DATA.search(markup)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _queries(data: dict) -> list:
    props = (data.get("props") or {}).get("pageProps") or {}
    return ((props.get("dehydratedState") or {}).get("queries")) or []


# -- greetinghr --------------------------------------------------------------

def greetinghr_openings(markup: str, url: str) -> Optional[list[Posting]]:
    """The openings a greetinghr careers page embeds; None when the page carries no list."""
    data = next_data(markup)
    if data is None:
        return None
    listed = next((query["state"].get("data") for query in _queries(data)
                   if query.get("queryKey", [None])[:1] == ["openings"]), None)
    if not isinstance(listed, list):
        return None
    parts = urlsplit(url)
    locale = (data.get("query") or {}).get("locale")
    prefix = f"{parts.scheme}://{parts.netloc}" + (f"/{locale}" if locale else "")
    postings = []
    for opening in listed:
        positions = ((opening.get("openingJobPosition") or {}).get("openingJobPositions")) or []
        posting = _greetinghr_posting(opening, positions, parts.netloc, prefix)
        if posting is not None:
            postings.append(posting)
    return postings


def _greetinghr_posting(opening: dict, positions: list, host: str, prefix: str) -> Optional[Posting]:
    """One greetinghr opening as a posting; None for one that is not up or is a talent pool."""
    number, title = opening.get("openingId"), " ".join((opening.get("title") or "").split())
    division = (opening.get("workspaceDivision") or {}).get("division") or ""
    if not number or not title or not opening.get("deploy", True):
        return None
    if TALENT_POOL.search(title) or TALENT_POOL.search(division):
        return None
    careers = {(position.get("jobPositionCareer") or {}).get("careerType") for position in positions}
    employments = [(position.get("jobPositionEmployment") or {}).get("employmentType") for position in positions]
    places = [short_location(((position.get("workspacePlace") or {}).get("place") or "")) for position in positions]
    first = positions[0] if positions else {}
    labels = [(first.get("workspaceField") or {}).get("field"), (first.get("workspaceOccupation") or {}).get("occupation"),
              (first.get("workspaceJob") or {}).get("job")]
    if {"NEW_COMER", "EXPERIENCED"} <= careers:
        career = "both"
    else:
        career = next((GREETING_CAREER[kind] for kind in ("EXPERIENCED", "NEW_COMER", "NOT_MATTER") if kind in careers), None)
    posting = Posting(
        id=f"{SOURCE_ID}:{host}:{number}", source=SOURCE_ID, url=f"{prefix}/o/{number}",
        title=title, company="",
        posted=kst_day(opening.get("openDate")), closes=kst_day(opening.get("dueDate")),
        career=career,
        employment=" · ".join(dict.fromkeys(
            GREETING_EMPLOYMENT[kind] for kind in employments if kind in GREETING_EMPLOYMENT)) or None,
        location=", ".join(dict.fromkeys(place for place in places if place)) or None,
        field=" > ".join(dict.fromkeys(label for label in labels if label)) or None,
    )
    posting.senmun = marks_senmun(posting)
    return posting


def _greetinghr_opening_data(markup: str) -> Optional[dict]:
    found = None
    for query in (_queries(next_data(markup) or {})):
        key = query.get("queryKey") or []
        if len(key) > 1 and key[1] == "getOpeningById":
            found = ((query.get("state") or {}).get("data") or {}).get("data")
    return found if isinstance(found, dict) and found.get("openingsInfo") else None


def greetinghr_opening(markup: str, url: str) -> tuple[Posting, str]:
    """The page of one greetinghr opening as a posting and its text, for firms whose own
    page links to their openings one by one. NotOpen when it is closed or a talent pool."""
    found = _greetinghr_opening_data(markup)
    if found is None:
        raise FetchError(f"공고 페이지의 형식이 바뀌었습니다: {url}")
    info = found["openingsInfo"]
    if info.get("status") not in (None, "OPEN"):
        raise NotOpen(url)
    parts = urlsplit(url)
    positions = ((found.get("jobPositionSetting") or {}).get("jobPositions")) or []
    # `deploy` says whether the opening is on the platform's own list. A firm that keeps
    # the list on its own page leaves it off there, and links to the opening itself.
    posting = _greetinghr_posting({**info, "deploy": True}, positions, parts.netloc, f"{parts.scheme}://{parts.netloc}")
    if posting is None:
        raise NotOpen(url)
    posting.url = url
    return posting, fill_text(posting, text.to_lines(info.get("detail") or ""))


def greetinghr_detail(markup: str, posting: Posting) -> str:
    info = (_greetinghr_opening_data(markup) or {}).get("openingsInfo") or {}
    if not info:
        raise FetchError(f"공고 페이지의 형식이 바뀌었습니다: {posting.url}")
    if info.get("status") not in (None, "OPEN"):
        raise NotOpen(posting.url)
    return fill_text(posting, text.to_lines(info.get("detail") or ""))


# -- ninehire ----------------------------------------------------------------

def ninehire_keys(sitemap: str) -> list[str]:
    """The posting addresses a ninehire sitemap lists."""
    return list(dict.fromkeys(url for url in SITEMAP_LOC.findall(sitemap) if "/job_posting/" in url))


def ninehire_listed(markup: str, url: str) -> list[str]:
    """The posting addresses a ninehire list page embeds (its first ten), for sites whose
    sitemap does not list them."""
    props = ((next_data(markup) or {}).get("props") or {}).get("pageProps") or {}
    origin = "https://" + urlsplit(url).netloc
    found = []
    for listing in (props.get("jobPostingsFallback") or {}).values():
        for row in (listing or {}).get("results") or []:
            if row.get("addressKey") and row.get("status") == "in_progress":
                found.append(f"{origin}/job_posting/{row['addressKey']}")
    return list(dict.fromkeys(found))


def opening_links(markup: str, base: str, platform: str) -> list[str]:
    """Links of a page to single openings on `platform`: a firm's own careers page that
    lists its openings there one by one."""
    found = []
    for href, _, _ in parse_links(markup).links:
        url = absolute(base, href)
        if url is None or not OPENING_PATH.search(urlsplit(url).path):
            continue
        match = ATS_HOST.search(urlsplit(url).netloc)
        if match and next(name for name in match.groups() if name).lower() == platform:
            found.append("https://" + url.split("://", 1)[1])
    return list(dict.fromkeys(found))


def list_pages(markup: str, base: str) -> list[str]:
    """Other pages of the same careers site that may hold its list of openings."""
    host = urlsplit(base).netloc
    here = base.split("#")[0].rstrip("/")
    found = []
    for href, pieces, _ in parse_links(markup).links:
        url = absolute(base, href)
        if url is None or urlsplit(url).netloc != host or url.rstrip("/") == here:
            continue
        label = " ".join(pieces)
        path = urlsplit(url).path
        if OPENING_PATH.search(path) or SUBPAGE.search(label):
            continue
        if LISTING.search(label) or re.search(r"직무|포지션|지원|apply|openings?", label, re.I) or re.search(
                r"position|job|opening|recruit|apply|guide", path, re.I):
            found.append(url)
    return list(dict.fromkeys(found))[:3]


def ninehire_posting(markup: str, url: str) -> tuple[Posting, str]:
    """A ninehire posting page as a posting and its text; NotOpen when it is closed."""
    props = ((next_data(markup) or {}).get("props") or {}).get("pageProps") or {}
    recruitment = props.get("recruitment") or {}
    title = " ".join((recruitment.get("externalTitle") or recruitment.get("title") or "").split())
    if not title:
        raise FetchError(f"공고 페이지의 형식이 바뀌었습니다: {url}")
    if recruitment.get("status") != "in_progress" or recruitment.get("jobPostingIsActive") is False:
        raise NotOpen(url)
    if TALENT_POOL.search(title):
        raise NotOpen(url)
    career = recruitment.get("career") or {}
    reception = recruitment.get("reception") or {}
    places = [short_location((place.get("addressName") or "").replace("대한민국", "").strip())
              for place in recruitment.get("jobLocations") or []]
    group = (recruitment.get("jobGroup") or {}).get("title")
    task = (recruitment.get("jobTask") or {}).get("title")
    parts = urlsplit(url)
    posting = Posting(
        id=f"{SOURCE_ID}:{parts.netloc}:{parts.path.rstrip('/').rsplit('/', 1)[-1]}", source=SOURCE_ID, url=url,
        title=title, company="", senmun=is_senmun(title),
        posted=kst_day(recruitment.get("createdAt")),
        closes=kst_day(reception.get("endAt") or recruitment.get("endAt")),
        career=NINEHIRE_CAREER.get(career.get("type")),
        employment=" · ".join(dict.fromkeys(
            NINEHIRE_EMPLOYMENT[kind] for kind in recruitment.get("employmentType") or []
            if kind in NINEHIRE_EMPLOYMENT)) or None,
        location=", ".join(dict.fromkeys(place for place in places if place)) or None,
        field=" > ".join(dict.fromkeys(label for label in (group, task) if label and label != title)) or None,
    )
    body = fill_text(posting, text.to_lines((props.get("jobPosting") or {}).get("content") or ""))
    return posting, body


# -- recruiter.co.kr ---------------------------------------------------------

def recruiter_jobs(sitemap: str) -> list[str]:
    return list(dict.fromkeys(url for url in SITEMAP_LOC.findall(sitemap) if re.search(r"/career/jobs/\d+", url)))


def recruiter_posting(markup: str, url: str) -> Posting:
    """A recruiter.co.kr posting: the page names it in its title and renders the rest in the browser."""
    match = TITLE_TAG.search(markup)
    title = " ".join(html.unescape(match.group(1)).split("|")[-1].split()) if match else ""
    if not title or re.search(r"채용\s*(?:사이트|공고)$", title):
        raise FetchError(f"공고 페이지의 형식이 바뀌었습니다: {url}")
    if TALENT_POOL.search(title):
        raise NotOpen(url)
    parts = urlsplit(url)
    return Posting(id=f"{SOURCE_ID}:{parts.netloc}:{parts.path.rstrip('/').rsplit('/', 1)[-1]}", source=SOURCE_ID,
                   url=url, title=title, company="", senmun=is_senmun(title), detailed=True)


# -- any other page ----------------------------------------------------------

def job_links(markup: str, base: str, today: Optional[date] = None) -> list[tuple[str, list[str]]]:
    """Links of a careers page that read like job titles, as (address, the text pieces of the link).

    Left out: the site's navigation, links marked closed, links whose own text
    dates them in an earlier year or past a deadline, files, and other sites'
    profiles of the firm.
    """
    today = today or date.today()
    here = base.split("#")[0].rstrip("/")
    found: dict[str, tuple[str, list[str]]] = {}
    for href, pieces, in_nav in parse_links(markup).links:
        url = absolute(base, href)
        label = " ".join(pieces)
        if in_nav or url is None or url.rstrip("/") == here or url in found:
            continue
        parts = urlsplit(url)
        if FOREIGN.search(parts.netloc) or FILE_LINK.search(parts.path):
            continue
        if not 6 <= len(label) <= 120 or not ROLE.search(label):
            continue
        if NOT_A_JOB.search(label) or CLOSED_WORD.search(label) or TALENT_POOL.search(label):
            continue
        days = [day for day in (parse_date(match.group(0)) for match in DATE.finditer(label)) if day]
        if days and max(days) < today.isoformat():
            continue
        years = [int(year) for year in YEAR.findall(label)]
        if years and max(years) < today.year:
            continue
        found[url] = (url, pieces)
    return list(found.values())[:MAX_LINKS]


def platform_link(markup: str, base: str) -> Optional[str]:
    """The careers site on a recruiting platform that a page sends its visitors to, if any.

    Links to single openings do not count (`opening_links` reads those).
    """
    for href, _, _ in parse_links(markup).links:
        url = absolute(base, href)
        if url and ATS_HOST.search(urlsplit(url).netloc) and not OPENING_PATH.search(urlsplit(url).path):
            parts = urlsplit(url)
            return f"https://{parts.netloc}{parts.path}"
    return None


def linked_platform(markup: str, base: str) -> Optional[str]:
    """The platform a page links its single openings to, if it does."""
    for platform in ("greetinghr", "ninehire"):
        if opening_links(markup, base, platform):
            return platform
    return None


def listing_link(markup: str, base: str) -> Optional[str]:
    """A link on a careers page that leads on to its list of openings ("채용공고 보기")."""
    here = base.split("#")[0].rstrip("/")
    for score, url, _ in careers_links(markup, base):
        if score >= 5 and url.rstrip("/") != here:
            return url
    return None


def _has_job_markup(markup: str) -> bool:
    for block in LD_JSON.findall(markup):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data, *(data.get("@graph") or [])] if isinstance(data, dict) else []
        if any(isinstance(item, dict) and item.get("@type") == "JobPosting" for item in items):
            return True
    return False


def pick_title(pieces: list[str], titles: list[str], company: str = "") -> str:
    """The job's name: what the posting's own page calls it, when the link agrees.

    A page titled with the firm's name alone names no job; the link's own words are used.
    """
    squeeze = lambda value: re.sub(r"\s+", "", value).lower()  # noqa: E731
    label = " ".join(pieces)
    haystack = squeeze(label)
    candidates = [part.strip() for title in titles for part in re.split(r"\s+[|·–—-]\s+", title)]
    agreed = [title for title in candidates if 4 <= len(title) <= 100 and squeeze(title) in haystack
              and firm_key(title) != firm_key(company)]
    if agreed:
        return max(agreed, key=len)
    # A card reads "Engineering / 로봇 SW 개발자 / 서울": the longest job-like piece is the name.
    named = [piece for piece in pieces if 4 <= len(piece) <= 80 and ROLE.search(piece) and not NOT_A_JOB.search(piece)]
    if named:
        return max(named, key=len)
    return label[:80].strip()


def page_posting(markup: str, url: str, pieces: list[str], today: Optional[date] = None,
                 company: str = "") -> tuple[Posting, str]:
    """A link from a careers page as a posting, when the page behind it is an open job posting.

    It must carry JobPosting markup or at least two signs of a posting: the headings
    postings have (담당업무, 자격요건, 우대사항, 전형절차 …) and a 접수기간 that has not
    ended (a posting whose body is a picture has only that). NotOpen when it says it is
    closed, its deadline has passed, or it was posted over a year ago with no deadline ahead.
    """
    today = today or date.today()
    lines = text.to_lines(markup)
    if any(CLOSED_PAGE.search(line) for line in lines):
        raise NotOpen(url)
    deadlines = [day for line in lines if DEADLINE_LINE.search(line) and len(line) < 120
                 for day in (parse_date(match.group(0)) for match in DATE.finditer(line)) if day]
    closes = max(deadlines) if deadlines else None
    if closes and closes < today.isoformat():
        raise NotOpen(url)
    kinds = {text.heading_kind(line) for line in lines} - {None}
    if len(kinds) + bool(closes) < 2 and not _has_job_markup(markup):
        raise NotOpen(url)
    posted = next((day for line in lines if POSTED_LINE.search(line) and len(line) < 60
                   for day in [parse_date(line)] if day), None)
    if posted and not closes and posted < (today - timedelta(days=STALE_DAYS)).isoformat():
        raise NotOpen(url)
    title = pick_title(pieces, parse_links(markup).titles, company)
    parts = urlsplit(url)
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    posting = Posting(id=f"{SOURCE_ID}:{parts.netloc}:{digest}", source=SOURCE_ID, url=url, title=title, company="",
                      senmun=is_senmun(title), posted=posted if posted and posted <= today.isoformat() else None,
                      closes=closes, location=find_location(lines))
    return posting, fill_text(posting, lines)


# ---------------------------------------------------------------------------
# The source
# ---------------------------------------------------------------------------

class CareersSource:
    """The careers pages of the listed firms, as one source of postings."""

    id = SOURCE_ID
    name = "업체 채용 페이지"
    operator = "각 업체"
    home = None

    def __init__(self, sites: Iterable[Site], workers: int = DEFAULTS["careers_workers"],
                 recheck_days: int = DEFAULTS["careers_recheck_days"], today: Optional[date] = None):
        self.sites = list(sites)
        self.workers = max(1, int(workers))
        self.recheck_days = int(recheck_days)
        self.today = today or datetime.now(store.KST).date()
        #: Set by `prepare`: what is stored, and how much may be read.
        self.known: dict[str, Posting] = {}
        self.refresh = False
        self.read_pages = True
        self.rediscover = False
        self.site_limit: Optional[int] = None
        #: Sites whose own page led to a recruiting platform while it was read.
        self._moved: list[Site] = []
        #: Filled by `list` for `detail`: each new posting's text, or why its page could not be read.
        self._bodies: dict[str, str] = {}
        self._failures: dict[str, str] = {}
        self._landing: dict[str, tuple[str, str]] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_config(cls, config: dict) -> "CareersSource":
        options = settings(config)
        return cls(load_sites(config), workers=options["careers_workers"], recheck_days=options["careers_recheck_days"])

    def prepare(self, known: dict, refresh: bool = False, read_pages: bool = True,
                limit: Optional[int] = None, rediscover: bool = False) -> None:
        """Told by the crawl before `list`: the stored postings (their pages are not read
        again unless `refresh`), whether posting pages may be read at all, and a cap on
        the number of sites for a trial run."""
        self.known = {key: value for key, value in known.items() if value.source == SOURCE_ID}
        self.refresh, self.read_pages, self.site_limit, self.rediscover = refresh, read_pages, limit, rediscover

    def save(self, config: dict) -> None:
        save_registry(config, self.sites)

    # -- finding the careers page ---------------------------------------------

    def _due(self, site: Site) -> bool:
        if self.rediscover or not site.checked_at:
            return True
        try:
            age = (self.today - date.fromisoformat(site.checked_at)).days
        except ValueError:
            return True
        # A firm without a careers link, or whose site failed, is looked at again later; one with
        # a link is trusted until the link stops working.
        return age >= self.recheck_days and not (site.careers_url and not site.error)

    def discover(self, site: Site, fetcher: PoliteFetcher) -> None:
        """Find the careers link on the firm's homepage and note which reader it needs.

        A homepage that cannot be read today leaves a link found earlier as it was.
        """
        site.checked_at, site.error = self.today.isoformat(), None
        try:
            final, markup = fetcher.get_page(site.homepage)
        except RobotsDisallowed:
            site.error = "robots.txt"
            site.careers_url = site.platform = None
            return
        except FetchError as exc:
            site.error = _reason(exc)
            return
        site.careers_url = site.platform = None
        if platform_of(final, markup) != "page":
            # The recorded homepage is the firm's careers site on a platform.
            site.careers_url, site.platform = final, platform_of(final, markup)
            with self._lock:
                self._landing[site.key] = (final, markup)
            return
        links = careers_links(markup, final)
        if not links:
            return
        site.careers_url = links[0][1]
        if ATS_HOST.search(urlsplit(site.careers_url).netloc):
            # A recruiting platform is read one site at a time, later, with its own pace.
            site.platform = platform_of(site.careers_url)
            return
        try:
            landing = fetcher.get_page(site.careers_url)
        except RobotsDisallowed:
            site.error = "robots.txt"
            return
        except FetchError as exc:
            site.error = _reason(exc)
            return
        self._settle(site, landing, fetcher)

    def _settle(self, site: Site, landing: tuple[str, str], fetcher: PoliteFetcher) -> None:
        """Follow a careers page to where its openings are, and keep that page for reading."""
        final, markup = landing
        site.platform = platform_of(final, markup)
        if site.platform == "page":
            listed_on = linked_platform(markup, final)
            if listed_on is not None:
                # The firm's page lists its openings on a platform one by one: this page stays
                # the list, and the openings are read in that platform's turn.
                site.careers_url, site.platform = final, listed_on
                return
            onward = platform_link(markup, final)
            if onward is not None:
                site.careers_url, site.platform = onward, platform_of(onward)
                return
            if not job_links(markup, final, self.today):
                onward = listing_link(markup, final)
            if onward:
                try:
                    final, markup = fetcher.get_page(onward)
                    site.platform = platform_of(final, markup)
                except FetchError:
                    final, markup = landing
        site.careers_url = final
        with self._lock:
            self._landing[site.key] = (final, markup)

    # -- reading the openings -------------------------------------------------

    def _stored(self, posting_id: str) -> Optional[Posting]:
        old = self.known.get(posting_id)
        if old is None or self.refresh or not old.detailed or TALENT_POOL.search(old.title):
            return None  # (a stored title that is no opening by today's rule is read again, and refused)
        return Posting.from_dict(old.to_dict())

    def _fail(self, posting: Posting, exc: Exception) -> None:
        with self._lock:
            self._failures[posting.id] = _reason(exc)

    def _keep(self, posting: Posting, body: str) -> None:
        with self._lock:
            self._bodies[posting.id] = body

    def read(self, site: Site, fetcher: PoliteFetcher) -> list[Posting]:
        """The open postings on one firm's careers page."""
        if not site.careers_url:
            return []
        with self._lock:
            landing = self._landing.pop(site.key, None)
        try:
            final, markup = landing or self._landing_page(site, fetcher)
            postings = self._reader(site)(site, final, markup, fetcher)
        except Moved:
            with self._lock:
                self._moved.append(site)
            return []
        except RobotsDisallowed:
            site.error = "robots.txt"
            return []
        except FetchError as exc:
            # One bad day must not close a firm's postings: what was stored stays as it was.
            site.error = _reason(exc)
            return self._previous(site)
        for posting in postings:
            posting.company, posting.firms = site.company, list(site.firms)
            posting.career = posting.career or title_career(posting.title)
        site.postings = len(postings)
        return postings[:MAX_PER_SITE]

    def _landing_page(self, site: Site, fetcher: PoliteFetcher) -> tuple[str, str]:
        try:
            return fetcher.get_page(site.careers_url)
        except RobotsDisallowed:
            raise
        except FetchError as exc:
            parts = urlsplit(site.careers_url)
            if "HTTP 404" not in str(exc) or not ATS_HOST.search(parts.netloc) or parts.path in ("", "/"):
                raise
            # A page of the firm's site on the platform was renamed: its front page leads on.
            final, markup = fetcher.get_page(f"https://{parts.netloc}/")
            site.careers_url = final
            return final, markup

    def _reader(self, site: Site) -> Callable:
        return {"greetinghr": self._greetinghr, "ninehire": self._ninehire, "recruiter": self._recruiter}.get(
            site.platform or "", self._page)

    def _previous(self, site: Site) -> list[Posting]:
        """The firm's postings that were open at the last crawl, as stored."""
        return [Posting.from_dict(old.to_dict()) for old in self.known.values()
                if old.open and old.company == site.company and set(old.firms) & set(site.firms)]

    def _greetinghr(self, site: Site, final: str, markup: str, fetcher: PoliteFetcher) -> list[Posting]:
        postings = greetinghr_openings(markup, final)
        if not postings:
            # A firm's own page that links to its openings one by one.
            links = opening_links(markup, final, "greetinghr")
            if links:
                return self._from_addresses(site, links, fetcher, greetinghr_opening)
            # The list is on another page of the careers site ("채용 중인 직무").
            for url in list_pages(markup, final) if platform_of(final, markup) == "greetinghr" else []:
                try:
                    found = greetinghr_openings(fetcher.get(url), url)
                except FetchError:
                    continue
                if found:
                    postings, site.careers_url = found, url
                    break
        if postings is None:
            raise FetchError("채용 페이지에 공고 목록이 없습니다")
        kept = []
        for posting in postings[:MAX_PER_SITE]:
            stored = self._stored(posting.id)
            if stored is not None:
                # The list gives today's facts; the text read earlier stays, and so does
                # what that text said about 전문연구요원.
                for name in (*TEXT_FIELDS, "detailed"):
                    setattr(posting, name, getattr(stored, name))
                posting.senmun = posting.senmun or stored.senmun
            elif self.read_pages:
                try:
                    self._keep(posting, greetinghr_detail(fetcher.get(posting.url), posting))
                except NotOpen:
                    continue
                except FetchError as exc:
                    self._fail(posting, exc)
            kept.append(posting)
        return kept

    def _from_addresses(self, site: Site, addresses: list[str], fetcher: PoliteFetcher,
                        parse: Callable[[str, str], tuple[Posting, str]]) -> list[Posting]:
        """Postings whose list gives only addresses: stored ones are reused, new ones opened."""
        kept = []
        for url in addresses[:MAX_PER_SITE]:
            parts = urlsplit(url)
            stored = self._stored(f"{SOURCE_ID}:{parts.netloc}:{parts.path.rstrip('/').rsplit('/', 1)[-1]}")
            if stored is not None:
                kept.append(stored)
                continue
            if not self.read_pages or self._rejected(site, url):
                continue
            try:
                posting, body = parse(fetcher.get(url), url)
            except NotOpen:
                site.rejected[url] = self.today.isoformat()
                continue
            except FetchError:
                continue  # one posting that cannot be read does not stop the firm's other ones
            self._keep(posting, body)
            kept.append(posting)
        return kept

    def _ninehire(self, site: Site, final: str, markup: str, fetcher: PoliteFetcher) -> list[Posting]:
        addresses = opening_links(markup, final, "ninehire")
        if platform_of(final, markup) == "ninehire":
            # The site itself: its sitemap lists the postings; the list page shows the newest ten.
            origin = "https://" + urlsplit(final).netloc
            try:
                listed = ninehire_keys(fetcher.get(origin + "/sitemap.xml"))
            except RobotsDisallowed:
                raise
            except FetchError:
                listed = []
            addresses = list(dict.fromkeys([*listed, *ninehire_listed(markup, final), *addresses]))
        return self._from_addresses(site, addresses, fetcher, ninehire_posting)

    def _recruiter(self, site: Site, final: str, markup: str, fetcher: PoliteFetcher) -> list[Posting]:
        origin = "https://" + urlsplit(final).netloc
        addresses = recruiter_jobs(fetcher.get(origin + "/app/seo/sitemap.xml"))
        return self._from_addresses(site, addresses, fetcher, lambda page, url: (recruiter_posting(page, url), ""))

    def _rejected(self, site: Site, url: str) -> bool:
        tried = site.rejected.get(url)
        if not tried:
            return False
        try:
            return (self.today - date.fromisoformat(tried)).days < REJECT_DAYS
        except ValueError:
            return False

    def _page(self, site: Site, final: str, markup: str, fetcher: PoliteFetcher) -> list[Posting]:
        kept = []
        for url, pieces in job_links(markup, final, self.today):
            digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
            stored = self._stored(f"{SOURCE_ID}:{urlsplit(url).netloc}:{digest}")
            if stored is not None:
                kept.append(stored)
                continue
            if not self.read_pages or self._rejected(site, url):
                continue
            try:
                # A posting hosted elsewhere (an applicant-tracking site) is read under that site's rules.
                page = fetcher.get(url)
                kind = platform_of(url, page)
                if kind != "page":
                    # The firm's own page lists openings kept on a recruiting platform under
                    # the firm's domain: they are read there, in that platform's turn.
                    site.platform, site.careers_url = kind, f"https://{urlsplit(url).netloc}/"
                    raise Moved(url)
                posting, body = page_posting(page, url, pieces, self.today, site.company)
                if firm_key(posting.title) == firm_key(site.company):
                    raise NotOpen(url)  # the link named the firm, not a job
            except (NotOpen, RobotsDisallowed):
                site.rejected[url] = self.today.isoformat()
                continue
            except FetchError:
                continue
            self._keep(posting, body)
            kept.append(posting)
        return kept

    # -- the source interface -------------------------------------------------

    def _lane(self, site: Site) -> str:
        """Sites of one hosting platform are read one after another: they are one server."""
        if site.platform in ("greetinghr", "ninehire", "recruiter"):
            return site.platform
        match = ATS_HOST.search(urlsplit(site.careers_url or site.homepage).netloc)
        return next(name for name in match.groups() if name).lower() if match else "web"

    def _run(self, groups: list[tuple[list[Site], bool]], work: Callable[[Site, PoliteFetcher], list],
             fetcher: PoliteFetcher) -> list:
        """Run `work` over groups of sites, one thread and one connection per group."""
        groups = [group for group in groups if group[0]]

        def run(group: tuple[list[Site], bool]) -> list:
            sites, shared = group
            own = fetcher.fork(shared_pace=shared, timeout=TIMEOUT, retries=0, https_only=True)
            results = []
            for site in sites:
                try:
                    results.extend(work(site, own) or [])
                except Exception as exc:  # one firm's odd page must not stop the others
                    site.error = f"읽는 중 오류: {type(exc).__name__}"
            return results

        if len(groups) <= 1 or self.workers == 1:
            return [item for group in groups for item in run(group)]
        with ThreadPoolExecutor(max_workers=len(groups)) as pool:
            return [item for chunk in pool.map(run, groups) for item in chunk]

    def _groups(self, sites: list[Site]) -> list[tuple[list[Site], bool]]:
        lanes: dict[str, list[Site]] = {}
        for site in sites:
            lanes.setdefault(self._lane(site), []).append(site)
        web = lanes.pop("web", [])
        groups = [(lane, True) for lane in lanes.values()]
        groups += [(web[start::self.workers], False) for start in range(self.workers)]
        return groups

    def list(self, fetcher: PoliteFetcher, progress: Progress = None) -> list[Posting]:
        progress = progress or (lambda message: None)
        sites = self.sites[:self.site_limit] if self.site_limit is not None else self.sites
        due = [site for site in sites if self._due(site)]
        if due:
            progress(f"{self.name}: 홈페이지 {len(due)}곳에서 채용 페이지를 찾습니다.")
            self._run(self._groups(due), lambda site, own: self.discover(site, own), fetcher)
        readable = [site for site in sites if site.careers_url and site.error != "robots.txt"]
        progress(f"{self.name}: {len(sites)}곳 중 {len(readable)}곳의 채용 페이지를 읽습니다.")
        for site in readable:
            site.error, site.postings = None, 0

        def read(site: Site, own: PoliteFetcher) -> list[Posting]:
            postings = self.read(site, own)
            if postings:
                progress(f"{self.name}: {site.company} · {PLATFORMS.get(site.platform or 'page', site.platform)} · "
                         f"공고 {len(postings)}건")
            return postings

        self._moved = []
        found = self._run(self._groups(readable), read, fetcher)
        if self._moved:
            found += self._run(self._groups(list(self._moved)), read, fetcher)
        tried = {site.key for site in (*due, *readable)}
        failed = sum(bool(site.error) and site.error != "robots.txt" for site in sites if site.key in tried)
        if len(tried) >= 5 and failed >= 0.9 * len(tried):
            # No connection, most likely: nothing is concluded about any firm's postings.
            raise SourceError(f"업체 사이트 {len(tried)}곳 중 {failed}곳을 읽지 못했습니다")
        # Sites left out of a trial run keep what is stored for them.
        skipped = [site for site in self.sites if site not in sites]
        found += [posting for site in skipped for posting in self._previous(site)]
        # Two labs of one company can lead to the same page: one posting, both labs.
        unique: dict[str, Posting] = {}
        for posting in found:
            first = unique.setdefault(posting.id, posting)
            first.firms = list(dict.fromkeys([*first.firms, *posting.firms]))
        return list(unique.values())

    def detail(self, fetcher: PoliteFetcher, posting: Posting) -> str:
        """The text of a posting `list` already opened; no request is made here."""
        if posting.id in self._failures:
            raise FetchError(self._failures.pop(posting.id))
        return self._bodies.pop(posting.id, "")

    def summary(self) -> dict:
        """What the last `list` found, for the crawl's report."""
        sites = self.sites[:self.site_limit] if self.site_limit is not None else self.sites
        by_platform: dict[str, int] = {}
        for site in sites:
            if site.careers_url:
                by_platform[site.platform or "page"] = by_platform.get(site.platform or "page", 0) + 1
        return {
            "sites": len(sites),
            "with_careers_page": sum(bool(site.careers_url) for site in sites),
            "with_postings": sum(site.postings > 0 for site in sites),
            "unreachable": sum(bool(site.error) and not site.careers_url for site in sites),
            "platforms": by_platform,
        }


def _reason(exc: Exception) -> str:
    """Why a page could not be read, short enough to store per site."""
    message = str(exc)
    for needle, reason in (("SSLError", "https 인증서 오류"), ("https 가 아닌", "https 미지원"),
                           ("연결하지 못했습니다", "연결 실패"), ("robots.txt", "robots.txt")):
        if needle in message:
            return reason
    match = re.search(r"HTTP (\d{3})", message)
    return f"HTTP {match.group(1)}" if match else message[:80]
