"""The job boards postings are read from. Why these two: docs/HIRING.md.

A source lists what is open now (`list`) and can read one posting's own page
(`detail`). Listing is a handful of requests; details are one request each, so
`crawl.py` asks for them only where they are used.

Both boards are public, need no login for these pages, and do not close them to
crawlers in robots.txt. Contact people, phone numbers and e-mail addresses on the
pages are never read into a posting.
"""

from __future__ import annotations

import html
import re
from typing import Callable, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

from firm_analyzer.hiring import text
from firm_analyzer.hiring.model import Posting, parse_career, parse_date, parse_education
from firm_analyzer.utils.polite_fetch import PoliteFetcher

Progress = Optional[Callable[[str], None]]
TOTAL = re.compile(r"총\s*게시물\s*:\s*([\d,]+)\s*건")
ROW = re.compile(r"<tr\b.*?</tr>", re.S | re.I)
CELL = re.compile(r"<(th|td)\b[^>]*>(.*?)</\1>", re.S | re.I)
ANCHOR = re.compile(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)


class SourceError(RuntimeError):
    """A board's page no longer looks the way this reader expects."""


def _query(url: str) -> dict:
    return {key: values[0] for key, values in parse_qs(urlsplit(text.strip_session(url)).query).items()}


def _clean(markup: str) -> str:
    return text.to_text(markup)


# ---------------------------------------------------------------------------
# 병역일터 (병무청)
# ---------------------------------------------------------------------------

class MmaSource:
    """병역일터 채용공고, filtered to 전문연구요원.

    Firms designated by the 병무청 post here, and only here is a posting tied to the
    designated lab itself (`byjjeopche_cd`), so every row is a posting a 전문연구요원
    can take. The board is small: about fifty postings at a time.
    """

    id = "mma"
    name = "병역일터"
    operator = "병무청"
    home = "https://work.mma.go.kr/caisBYIS/search/cygonggogeomsaek.do?eopjong_gbcd=2&menu_id=m_m7_1"
    base = "https://work.mma.go.kr/caisBYIS/search"
    #: 복무형태: 1 산업기능요원, 2 전문연구요원, 3 승선근무예비역.
    kind = "2"
    page_size = 100

    def posting_url(self, number: str, firm_code: str) -> str:
        query = urlencode({"menu_id": "m_m7_1", "cygonggo_no": number,
                           "byjjeopche_cd": firm_code, "eopjong_gbcd": self.kind})
        return f"{self.base}/cygonggogeomsaekView.do?{query}"

    def parse_list(self, page: str) -> tuple[list[Posting], Optional[int]]:
        total = TOTAL.search(page)
        postings = []
        for row in ROW.findall(page):
            link = ANCHOR.search(row)
            if not link or "cygonggogeomsaekView" not in link.group(1):
                continue
            query = _query(link.group(1))
            number, firm_code = query.get("cygonggo_no"), query.get("byjjeopche_cd", "")
            cells = [_clean(cell) for _, cell in CELL.findall(row)]
            if not number or len(cells) < 5:
                continue
            postings.append(Posting(
                id=f"{self.id}:{number}", source=self.id, url=self.posting_url(number, firm_code),
                title=_clean(link.group(2)), company=cells[2], senmun=True,
                closes=parse_date(cells[3]), posted=parse_date(cells[4]), employment="전문연구요원",
            ))
        return postings, int(total.group(1).replace(",", "")) if total else None

    def list(self, fetcher: PoliteFetcher, progress: Progress = None) -> list[Posting]:
        postings: dict[str, Posting] = {}
        page_index = 1
        while True:
            page = fetcher.get(f"{self.base}/cygonggogeomsaek.do", params={
                "eopjong_gbcd": self.kind, "pageUnit": self.page_size,
                "pageIndex": page_index, "menu_id": "m_m7_1",
            })
            found, total = self.parse_list(page)
            if total is None:
                raise SourceError("병역일터 채용공고 목록에서 게시물 수를 찾지 못했습니다 (화면 구조가 바뀐 듯합니다).")
            new = [posting for posting in found if posting.id not in postings]
            postings.update((posting.id, posting) for posting in new)
            if progress:
                progress(f"{self.name}: 목록 {page_index}쪽, {len(postings)}/{total}건")
            if not new or len(postings) >= total:
                break
            page_index += 1
        return list(postings.values())

    def parse_detail(self, page: str, posting: Posting) -> str:
        """Fill `posting` from its own page and return the page's text, for labelling.

        The 담당자정보 table is skipped whole."""
        fields: dict[str, str] = {}
        remarks: list[str] = []
        for table in re.findall(r"<table\b.*?</table>", page, re.S | re.I):
            caption = re.search(r"<caption>(.*?)</caption>", table, re.S | re.I)
            caption_text = _clean(caption.group(1)) if caption else ""
            if "담당자" in caption_text:
                continue
            if "비고" in caption_text.replace(" ", ""):
                remarks = [line for _, cell in CELL.findall(table) for line in text.to_lines(cell)]
                continue
            for row in ROW.findall(table):
                cells = CELL.findall(row)
                for (kind, label), (next_kind, value) in zip(cells, cells[1:]):
                    if kind.lower() == "th" and next_kind.lower() == "td":
                        fields.setdefault(_clean(label).replace(" ", ""), _clean(value))
        if "요원형태" not in fields and "고용형태" not in fields:
            raise SourceError(f"병역일터 채용공고 화면 구조가 바뀐 듯합니다: {posting.url}")

        posting.company = fields.get("업체명") or posting.company
        posting.posted = parse_date(fields.get("등록일자")) or posting.posted
        posting.closes = parse_date(fields.get("접수기간")) or posting.closes
        posting.career = parse_career(fields.get("자격요원"))
        posting.education = parse_education(fields.get("최종학력"))
        service = fields.get("요원형태")  # 현역 | 보충역
        posting.employment = " · ".join(part for part in (fields.get("고용형태"), service) if part) or posting.employment
        posting.salary = text.scrub(fields.get("급여조건", "")) or None
        posting.headcount = fields.get("모집인원") or None
        posting.location = short_location(fields.get("주소", ""))
        duty = text.scrub(fields.get("담당업무", ""))
        major = fields.get("전공계열", "")
        posting.field = " / ".join(part for part in (duty, major) if part) or None

        sections = text.split_sections(remarks)
        posting.duties = sections["duties"] or ([duty] if duty else [])
        posting.requirements = sections["requirements"]
        posting.preferred = sections["preferred"]
        extras = [fields.get("외국어", ""), fields.get("자격증", "")]
        posting.detailed = True
        return "\n".join([*remarks, *extras])

    def detail(self, fetcher: PoliteFetcher, posting: Posting) -> str:
        return self.parse_detail(fetcher.get(posting.url), posting)


# ---------------------------------------------------------------------------
# R&D Job (한국산업기술진흥협회 이공계인력중개센터)
# ---------------------------------------------------------------------------

class RndJobSource:
    """알앤디잡: KOITA's job board for firms with a research lab.

    Two listings are read: the 전문연구요원 채용관 (every posting is for 전문연구요원)
    and the 우수기술기업 채용관 (all R&D postings, a few hundred). Each card carries
    the board's NCS 직무 분류, so a role can be told without opening the posting.
    Most of the general listing is relayed from 워크넷 (고용24); those have the same
    page layout under another name and are read the same way.
    """

    id = "rndjob"
    name = "알앤디잡"
    operator = "한국산업기술진흥협회(KOITA)"
    home = "https://www.rndjob.or.kr/info/sp_rsch.asp"
    base = "https://www.rndjob.or.kr/info"
    page_size = 100
    #: (listing page, every row is for 전문연구요원)
    listings = (("sp_rsch.asp", True), ("entire_notice.asp", False))
    COUNT = re.compile(r"현재 채용중인 게시물\s*(?:<[^>]+>\s*)*([\d,]+)")
    CARD = '<div class="job-card">'

    def __init__(self, include_general: bool = True):
        self.include_general = include_general

    def posting_url(self, number: str, page: str) -> str:
        return f"{self.base}/{page}?gno={number}"

    @staticmethod
    def _class_text(card: str, name: str) -> list[str]:
        """Text of every element of class `name` in a card (no nesting in these cards)."""
        pattern = rf"<(\w+)\b[^>]*class=\"[^\"]*\b{re.escape(name)}\b[^\"]*\"[^>]*>(.*?)</\1>"
        return [_clean(body) for _, body in re.findall(pattern, card, re.S | re.I)]

    def parse_list(self, page: str, senmun: bool) -> tuple[list[Posting], Optional[int], int]:
        """Postings on a listing page, the board's count of open postings, and the cards read."""
        count = self.COUNT.search(page)
        postings = []
        cards = page.split(self.CARD)[1:]
        for card in cards:
            title = re.search(r"<h2\b[^>]*class=\"card-title\"[^>]*>\s*<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
                              card, re.S | re.I)
            if not title:
                continue
            href = html.unescape(title.group(1))
            number = _query(href).get("gno")
            view = urlsplit(href).path.rsplit("/", 1)[-1]
            if not number or not re.fullmatch(r"(?:sp_)?eview01(?:_worknet)?\.asp", view):
                continue
            company = (self._class_text(card, "brand-logo") or [""])[0]
            tags = self._class_text(card, "card-tag")
            meta = re.search(r"<p\b[^>]*class=\"card-meta\"[^>]*>(.*?)</p>", card, re.S | re.I)
            spans = [_clean(span) for span in re.findall(r"<span\b[^>]*>(.*?)</span>", meta.group(1), re.S)] if meta else []
            field = (self._class_text(card, "card-sub") or [""])[0]
            dates = (self._class_text(card, "card-date") or [""])[0]
            start, _, end = dates.partition("~")
            postings.append(Posting(
                id=f"{self.id}:{number}", source=self.id, url=self.posting_url(number, view),
                title=_clean(title.group(2)), company=company, senmun=senmun,
                posted=parse_date(start), closes=parse_date(end),
                education=parse_education(tags[0]) if tags else None,
                career=parse_career(tags[1]) if len(tags) > 1 else None,
                location=" ".join(dict.fromkeys(spans[0].split())) or None if spans else None,
                employment=(spans[1] or None) if len(spans) > 1 else None,
                field=re.sub(r"^NCS직무표준\s*>\s*", "", field) or None,
            ))
        return postings, int(count.group(1).replace(",", "")) if count else None, len(cards)

    def _list_one(self, fetcher: PoliteFetcher, listing: str, senmun: bool, progress: Progress) -> list[Posting]:
        postings: dict[str, Posting] = {}
        page_index = 1
        while True:
            page = fetcher.get(f"{self.base}/{listing}", params={"gcnt": self.page_size, "page": page_index})
            found, total, cards = self.parse_list(page, senmun)
            if total is None:
                raise SourceError(f"알앤디잡 {listing} 목록에서 게시물 수를 찾지 못했습니다 (화면 구조가 바뀐 듯합니다).")
            if cards and not found:
                raise SourceError(f"알앤디잡 {listing} 목록의 공고를 읽지 못했습니다 (화면 구조가 바뀐 듯합니다).")
            postings.update((posting.id, posting) for posting in found if posting.id not in postings)
            if progress:
                progress(f"{self.name}: {listing} {page_index}쪽, {len(postings)}/{total}건")
            if not cards or page_index * self.page_size >= total:
                break
            page_index += 1
        return list(postings.values())

    def list(self, fetcher: PoliteFetcher, progress: Progress = None) -> list[Posting]:
        postings: dict[str, Posting] = {}
        for listing, senmun in self.listings:
            if not senmun and not self.include_general:
                continue
            for posting in self._list_one(fetcher, listing, senmun, progress):
                postings.setdefault(posting.id, posting)  # the 전문연구요원 row wins
        return list(postings.values())

    def parse_detail(self, page: str, posting: Posting) -> str:
        """Fill `posting` from its own page and return the posting's text, for labelling."""
        box = re.search(r"<div class=\"notice_info_box\">(.*?)(?:<ul class=\"basic_tab|<div class=\"sub_each2)", page, re.S)
        if not box:
            raise SourceError(f"알앤디잡 채용공고 화면 구조가 바뀐 듯합니다: {posting.url}")
        info = {
            _clean(label).replace(" ", ""): value
            for label, value in re.findall(r"<dt\b[^>]*>(.*?)</dt>\s*<dd\b[^>]*>(.*?)</dd>", box.group(1), re.S | re.I)
        }
        name = re.search(r"<p class=\"name\">(.*?)</p>", box.group(1), re.S)
        posting.company = (_clean(name.group(1)) if name else "") or posting.company
        posting.career = parse_career(_clean(info.get("경력", ""))) or posting.career
        posting.education = parse_education(_clean(info.get("학력", ""))) or posting.education
        posting.employment = _clean(info.get("고용형태", "")) or posting.employment
        posting.salary = text.scrub(_clean(info.get("급여조건", ""))) or None
        posting.location = regions(info.get("지역", "")) or posting.location
        period = info.get("접수기간", "")
        start = re.search(r"시작일\s*</span>\s*([\d.\-/ ]+)", period)
        end = re.search(r"마감일\s*</span>\s*([\d.\-/ ]+)", period)
        posting.posted = parse_date(start.group(1) if start else None) or posting.posted
        posting.closes = parse_date(end.group(1) if end else None) or posting.closes
        for item in re.findall(r"<ul class=\"info_list2\">(.*?)</ul>", box.group(1), re.S):
            for line in text.to_lines(item):
                if line.startswith("NCS"):
                    posting.field = re.sub(r"^NCS직무표준\s*>\s*", "", line)
                elif re.search(r"\d+\s*명|모집", line):
                    # The form's default when the firm gives no number is "0명 모집".
                    posting.headcount = None if re.match(r"0\s*명", line) else line

        # The free-form body the firm wrote, then the board's own form fields below it.
        _, _, body = page.partition('<div class="basic_tab_con">')
        body, _, _ = body.partition('class="con apply_btn_wrap"')
        free, _, form = body.partition('<div class="sub_each2')
        sections = text.split_sections(text.to_lines(free))
        form_sections = {}
        for label, content in re.findall(
                r"<p class=\"sub_tit2\">(.*?)</p>\s*<div class=\"pl_22[^\"]*\">(.*?)</div>", '<div class="sub_each2' + form, re.S):
            form_sections[_clean(label)] = text.split_sections([_clean(label), *text.to_lines(content)])
        for kind, label in (("duties", "담당업무"), ("requirements", "자격사항"), ("preferred", "우대사항")):
            filled = (form_sections.get(label) or {}).get(kind)
            setattr(posting, kind, sections[kind] or filled or [])
        posting.detailed = True
        return "\n".join(text.to_lines(body))

    def detail(self, fetcher: PoliteFetcher, posting: Posting) -> str:
        return self.parse_detail(fetcher.get(posting.url), posting)


SIDO = re.compile(
    r"^(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충청북|충청남|충북|충남|전라북|전라남|전북|전남|경상북|경상남|경북|경남|제주)"
    r"[가-힣]*\s+([가-힣]+[시군구])?")
SIDO_SHORT = {"충청북": "충북", "충청남": "충남", "전라북": "전북", "전라남": "전남", "경상북": "경북", "경상남": "경남"}


def regions(markup: str) -> Optional[str]:
    """
    알앤디잡's 지역 cell as the other board writes regions.

    "서울(동대문구)<br>서울(서초구)<br>" -> "서울 동대문구, 서울 서초구". Relayed
    postings carry the line break as escaped text, and a region can be repeated.
    """
    found = []
    for piece in re.split(r"<br\s*/?>", html.unescape(markup), flags=re.I):
        region = " ".join(re.sub(r"\s*\(([^)]*)\)", r" \1", _clean(piece)).split())
        if region and region not in found:
            found.append(region)
    return ", ".join(found) or None


def short_location(address: str) -> Optional[str]:
    """"서울특별시 영등포구 당산로90 …" -> "서울 영등포구": where, not the street address."""
    match = SIDO.match(address.strip())
    if not match:
        return None
    sido = SIDO_SHORT.get(match.group(1), match.group(1))
    return f"{sido} {match.group(2)}" if match.group(2) else sido


def all_sources(include_general: bool = True) -> list:
    return [MmaSource(), RndJobSource(include_general=include_general)]


def source_info() -> list[dict]:
    """Name, operator and address of each source, for the page that credits them.

    The firms' own careers pages (hiring/careers.py) are one source with no address
    of its own: each posting links to the firm's page.
    """
    from firm_analyzer.hiring.careers import CareersSource  # it imports this module

    return [{"id": source.id, "name": source.name, "operator": source.operator, "home": source.home}
            for source in (*all_sources(), CareersSource)]
