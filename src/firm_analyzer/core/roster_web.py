#!/usr/bin/env python3
"""병역일터 (work.mma.go.kr): the yearly list's notice and the designated-firm directory.

Two things on 병역일터 matter to this project:

- 공지사항. Every December the 병무청 posts next year's 전문연구요원 인원배정 there,
  with the list attached as a PDF. `find_roster_announcement` finds that post and
  `download_roster` saves its attachment, ready for `roster.import_roster`.
- 병역지정업체 검색. Every firm designated for 전문연구요원, including those with no
  seats this year. `crawl_designated` reads it into a table.

Every request goes through `PoliteFetcher` (robots.txt, one request at a time,
a pause between two). A firm's page also shows its 전화번호 and 팩스번호; they are
never read into the table.

CLI (subcommands of `firm-roster`):

    firm-roster find                      # the newest official post and its attachment
    firm-roster find --year 2027
    firm-roster fetch --dry-run           # what would be downloaded
    firm-roster fetch --import            # download to data/uploads/ and import it
    firm-roster designated                # data/designated_<date>.csv
    firm-roster designated --details --limit 20 -o sample.csv

Source: 병무청 (https://work.mma.go.kr). Name it when you publish anything made from these pages.
"""

from __future__ import annotations

import html
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urljoin, urlsplit

import pandas as pd

from firm_analyzer.core import roster
from firm_analyzer.utils.polite_fetch import FetchError, PoliteFetcher

HOST = "work.mma.go.kr"
BASE_URL = f"https://{HOST}"
BOARD_LIST = f"{BASE_URL}/caisBYIS/board/boardList.do"
BOARD_VIEW = f"{BASE_URL}/caisBYIS/board/boardView.do"
DIRECTORY_LIST = f"{BASE_URL}/caisBYIS/search/byjjecgeomsaek.do"
DIRECTORY_VIEW = f"{BASE_URL}/caisBYIS/search/byjjecgeomsaekView.do"
#: 공지사항 of 병역일터.
BOARD_PARAMS = {"menu_id": "m_m8_6", "tmpl_id": "1", "gesipan_gbcd": "13"}
#: Search the board by 제목.
SEARCH_BY_TITLE = "1"
ROSTER_KEYWORD = "전문연구요원 인원배정"
#: The post that carries the list. Regional offices post look-alikes ("(경인청) 2027년
#: 현역 인원배정 관련 …"), so the author must be 병무청 itself as well.
OFFICIAL_TITLE = re.compile(r"(20\d\d)년도?\s*전문연구요원\s*인원배정")
OFFICIAL_OFFICE = "병무청"
#: Search result pages read when looking for the list (ten posts each, newest first).
SEARCH_PAGES = 3
#: Attachments `download_roster` will save.
ALLOWED_SUFFIXES = (".pdf", ".csv", ".xlsx", ".hwp")
#: Of those, the ones `firm-roster import` reads.
IMPORTABLE_SUFFIXES = (".pdf", ".csv")
MAX_FILENAME_STEM = 100

#: eopjong_gbcd of the directory.
KINDS = {"1": "산업기능요원", "2": "전문연구요원", "3": "승선근무예비역"}
PAGE_UNIT = 100
#: A directory far past its real size means the paging was misread.
MAX_PAGES = 300
DIRECTORY_COLUMNS = ("업체명", "선정년도", "관할청", "채용유무", "업체코드")
#: 병역일터's label on a firm's page -> our column. Only these are kept, so the page's
#: 전화번호 and 팩스번호 never reach the table.
DETAIL_LABELS = {
    "주소": "소재지",
    "업종": "업종",
    "기업규모": "기업규모",
    "연구분야": "연구분야",
    "현역배정인원": "현역배정인원",
    "보충역배정인원": "보충역배정인원",
    "현역편입인원": "현역편입인원",
    "보충역편입인원": "보충역편입인원",
    "현역복무인원": "현역복무인원",
    "보충역복무인원": "보충역복무인원",
}
DETAIL_COLUMNS = tuple(DETAIL_LABELS.values())
#: Firm pages that may fail in a row before the crawl stops asking for more.
MAX_DETAIL_FAILURES = 3


class RosterWebError(roster.RosterError):
    """A 병역일터 page or attachment that is not what was expected. Safe to show users."""


@dataclass
class Attachment:
    name: str
    url: str
    #: As the page shows it: "734KB".
    size: str = ""


@dataclass
class Announcement:
    """One post on 병역일터's 공지사항."""

    post_id: str
    title: str
    #: The author: 병무청, or a regional office.
    office: str
    #: 작성일, YYYY-MM-DD.
    posted: str
    has_file: bool
    url: str
    #: Filled by `announcement_detail`; the search result only says whether there is a file.
    attachments: list = field(default_factory=list)
    body: str = ""

    @property
    def year(self) -> Optional[int]:
        """The year of the list a "2027년도 전문연구요원 인원배정" title announces."""
        match = OFFICIAL_TITLE.search(self.title)
        return int(match.group(1)) if match else None

    @property
    def official(self) -> bool:
        """Posted by 병무청 itself under the list's title."""
        return self.office == OFFICIAL_OFFICE and self.year is not None


# ---------------------------------------------------------------------------
# Reading the pages
# ---------------------------------------------------------------------------

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"<br\s*/?>", re.I)
_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<(t[hd])\b([^>]*)>(.*?)</\1\s*>", re.S | re.I)
_LINK = re.compile(r'<a\b[^>]*?\bhref="([^"]*)"([^>]*)>(.*?)</a>(?:\s*\(([^()<]*)\))?', re.S | re.I)
_SESSION = re.compile(r";jsessionid=[^?#]*", re.I)
_TOTAL = re.compile(r"총\s*게시물\s*:\s*([\d,]+)\s*건\s*\(\s*(\d+)\s*/\s*(\d+)\s*페이지\s*\)")
_BOARD_CALL = re.compile(r"fnBoardView\((.*?)\)\s*;", re.S)
_QUOTED = re.compile(r"'((?:[^'\\]|\\.)*)'")
_FIRM_CODE = re.compile(r"byjjeopche_cd=(\d+)")
_IMAGE_ALT = re.compile(r'<img\b[^>]*\balt="([^"]*)"', re.I)
_HEADCOUNT = re.compile(r"(\d[\d,]*)\s*명")


def _plain(fragment: str) -> str:
    """HTML as one line of text."""
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def _lines(fragment: str) -> str:
    """HTML as text that keeps its line breaks, for a post's body."""
    lines = (_plain(line) for line in _BREAK.split(fragment))
    return "\n".join(lines).strip()


def _rows(page: str) -> list:
    """Each table row as [(tag, attributes, inner HTML), …].

    Comments go first: the directory keeps a commented-out `<td></td>` inside every row.
    """
    page = _COMMENT.sub("", page)
    return [
        [(tag.lower(), attributes, inner) for tag, attributes, inner in _CELL.findall(row)]
        for row in _ROW.findall(page)
    ]


def clean_url(href: str) -> str:
    """A link from a page as an absolute address, without the `;jsessionid=…` the site adds."""
    return _SESSION.sub("", urljoin(BASE_URL, html.unescape(href.strip())))


def page_count(page: str) -> Optional[tuple]:
    """(posts, this page, last page) from "총 게시물 : 1,608건 (1/17 페이지)"; None when it is missing."""
    match = _TOTAL.search(_plain(_COMMENT.sub("", page)))
    if not match:
        return None
    return int(match.group(1).replace(",", "")), int(match.group(2)), int(match.group(3))


def post_url(post_id: str) -> str:
    return f"{BOARD_VIEW}?menu_id={BOARD_PARAMS['menu_id']}&tmpl_id={BOARD_PARAMS['tmpl_id']}" \
           f"&gesipan_gbcd={BOARD_PARAMS['gesipan_gbcd']}&ilryeon_no={post_id}"


def parse_board(page: str) -> list[Announcement]:
    """The posts on one page of 공지사항 (번호, 제목, 지방청, 작성일, 첨부, 조회수)."""
    posts = []
    for cells in _rows(page):
        at = next((index for index, cell in enumerate(cells) if "fnBoardView" in cell[2]), None)
        if at is None or len(cells) < at + 3:
            continue
        call = _BOARD_CALL.search(html.unescape(cells[at][2]))
        arguments = _QUOTED.findall(call.group(1)) if call else []
        if len(arguments) < 3 or not arguments[2].isdigit():
            continue
        # fnBoardView(menu, board, post id, page, keyword, condition, unit, "title`timestamp").
        # The last argument is the whole title; with a quote inside it the split is off, so
        # the link text is used instead.
        title = _plain(arguments[-1].split("`")[0]) if len(arguments) == 8 else ""
        file_cell = cells[at + 3][2] if len(cells) > at + 3 else ""
        posts.append(Announcement(
            post_id=arguments[2],
            title=title or _plain(cells[at][2]),
            office=_plain(cells[at + 1][2]),
            posted=_plain(cells[at + 2][2]),
            has_file="<img" in file_cell.lower() or "다운로드" in file_cell,
            url=post_url(arguments[2]),
        ))
    return posts


def parse_attachments(page: str) -> list[Attachment]:
    """The files of a post: the links in its 첨부파일 cell."""
    attachments = []
    for cells in _rows(page):
        for _, attributes, inner in cells:
            if "attach_file" not in attributes:
                continue
            for href, link_attributes, text, size in _LINK.findall(inner):
                if "downloadCbfile" not in href:
                    continue
                name = _plain(text)
                if not name:  # an icon only: the tooltip is "<file name> 파일다운로드"
                    tooltip = re.search(r'title="([^"]*)"', link_attributes)
                    name = re.sub(r"\s*파일\s*다운로드$", "", html.unescape(tooltip.group(1))) if tooltip else ""
                if name:
                    attachments.append(Attachment(name=name, url=clean_url(href), size=_plain(size)))
    return attachments


def parse_announcement(page: str, post_id: str) -> Announcement:
    """A post's own page: 제목, 작성자, 작성일, 첨부파일 and the text."""
    labelled, body = {}, ""
    for cells in _rows(page):
        label = None
        for tag, attributes, inner in cells:
            if tag == "th":
                label = _plain(inner)
            elif "context" in attributes:
                body = _lines(inner)
            elif label:
                labelled.setdefault(label, _plain(inner))
                label = None
    if not labelled.get("제목"):
        raise RosterWebError(f"병역일터 게시물 {post_id} 을(를) 읽지 못했습니다. 삭제되었거나 화면 구성이 바뀌었을 수 있습니다.")
    attachments = parse_attachments(page)
    return Announcement(
        post_id=post_id,
        title=labelled["제목"],
        office=labelled.get("작성자", ""),
        posted=labelled.get("작성일", ""),
        has_file=bool(attachments),
        url=post_url(post_id),
        attachments=attachments,
        body=body,
    )


def parse_directory(page: str) -> list[dict]:
    """The firms on one page of the directory (업체명, 선정년도, 지방청, 채용유무).

    The search form above the result is a table too; only rows that link to a firm count.
    """
    firms = []
    for cells in _rows(page):
        codes = [_FIRM_CODE.search(html.unescape(inner)) for _, _, inner in cells]
        at = next((index for index, code in enumerate(codes) if code), None)
        if at is None:
            continue

        def cell(offset: int) -> str:
            if at + offset >= len(cells):
                return ""
            inner = cells[at + offset][2]
            alt = _IMAGE_ALT.search(inner)  # a mark shown as an icon
            return _plain(inner) or (html.unescape(alt.group(1)).strip() if alt else "")

        firms.append({
            "업체명": cell(0), "선정년도": cell(1), "관할청": cell(2), "채용유무": cell(3),
            "업체코드": codes[at].group(1),
        })
    return firms


def parse_firm(page: str) -> dict:
    """The kept fields of a firm's page, under our column names. Phone and fax are not among them."""
    fields = {}
    for cells in _rows(page):
        label = None
        for tag, _, inner in cells:
            if tag == "th":
                label = _plain(inner)
            elif label:
                column = DETAIL_LABELS.get(label)
                if column and column not in fields:
                    value = _plain(inner)
                    headcount = _HEADCOUNT.fullmatch(value)  # "241명" -> "241"
                    fields[column] = headcount.group(1).replace(",", "") if headcount else value
                label = None
    return fields


# ---------------------------------------------------------------------------
# The yearly list's notice
# ---------------------------------------------------------------------------

def find_announcements(fetcher: PoliteFetcher, keyword: str = ROSTER_KEYWORD, pages: int = 1) -> list[Announcement]:
    """Posts on 공지사항 whose title contains `keyword`, newest first. One request per page."""
    posts, seen = [], set()
    for index in range(1, max(1, pages) + 1):
        page = fetcher.get(BOARD_LIST, {
            **BOARD_PARAMS, "searchCondition": SEARCH_BY_TITLE, "searchKeyword": keyword, "pageIndex": str(index),
        })
        fresh = [post for post in parse_board(page) if post.post_id not in seen]
        seen.update(post.post_id for post in fresh)
        posts.extend(fresh)
        count = page_count(page)
        if not fresh or count is None or index >= count[2]:
            break
    return posts


def announcement_detail(fetcher: PoliteFetcher, post_id: str) -> Announcement:
    """A post with its attachments and text. One request."""
    post_id = str(post_id)
    if not post_id.isdigit():
        raise RosterWebError(f"올바르지 않은 게시물 번호입니다: {post_id}")
    return parse_announcement(fetcher.get(BOARD_VIEW, {**BOARD_PARAMS, "ilryeon_no": post_id}), post_id)


def pick_roster_announcement(posts: list[Announcement], year: Optional[int] = None) -> Optional[Announcement]:
    """The official list among `posts`: the one for `year`, else the newest year's."""
    official = [post for post in posts if post.official and (year is None or post.year == year)]
    return max(official, key=lambda post: (post.year, post.posted), default=None)


def find_roster_announcement(fetcher: PoliteFetcher, year: Optional[int] = None) -> Optional[Announcement]:
    """The 병무청 post that carries the list, with its attachments; None when it is not posted yet.

    Without `year`, the newest list. Two requests: the search and the post.
    """
    post = pick_roster_announcement(find_announcements(fetcher, pages=SEARCH_PAGES), year)
    return announcement_detail(fetcher, post.post_id) if post else None


def safe_filename(name: str) -> str:
    """An attachment's name as a plain file name; refuses types that are not a list."""
    cleaned = unicodedata.normalize("NFC", str(name or "")).replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "", cleaned)
    cleaned = re.sub(r"\s+", "_", cleaned.strip()).lstrip(".")
    stem, dot, suffix = cleaned.rpartition(".")
    suffix = f".{suffix.lower()}" if dot else ""
    if suffix not in ALLOWED_SUFFIXES or not stem:
        raise RosterWebError(
            f"내려받을 수 없는 첨부 파일입니다: {name!s} ({', '.join(ALLOWED_SUFFIXES)} 만 받습니다)"
        )
    return f"{stem[:MAX_FILENAME_STEM]}{suffix}"


def pick_roster_attachment(attachments: list[Attachment]) -> Optional[Attachment]:
    """The attachment most likely to be the list: a PDF or CSV named 인원배정 first."""
    def rank(attachment: Attachment) -> tuple:
        suffix = Path(attachment.name).suffix.lower()
        return (
            suffix not in IMPORTABLE_SUFFIXES,
            "인원배정" not in attachment.name.replace(" ", ""),
            ALLOWED_SUFFIXES.index(suffix),
        )

    allowed = [item for item in attachments if Path(item.name).suffix.lower() in ALLOWED_SUFFIXES]
    return min(allowed, key=rank, default=None)


def download_roster(fetcher: PoliteFetcher, attachment: Attachment, dest_dir) -> Path:
    """Save a post's attachment under `dest_dir` and return its path. One request.

    Only a .pdf, .csv, .xlsx or .hwp served by 병역일터 is saved, and only when the
    bytes are that kind of file: an expired link answers with an HTML page.
    """
    filename = safe_filename(attachment.name)
    target = urlsplit(attachment.url)
    if target.scheme != "https" or target.netloc != HOST or not target.path.startswith("/caisBYIS/"):
        raise RosterWebError(f"병역일터의 첨부 파일 주소가 아닙니다: {attachment.url}")
    payload = fetcher.get_bytes(attachment.url)
    head = payload[:512].lstrip().lower()
    if not payload or head.startswith((b"<!doctype", b"<html")) or (
        filename.endswith(".pdf") and not payload.startswith(b"%PDF")
    ):
        raise RosterWebError(f"{attachment.name} 대신 다른 내용이 내려왔습니다. 병역일터에서 직접 내려받아 주세요.")
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / filename
    path.write_bytes(payload)
    return path


# ---------------------------------------------------------------------------
# The designated-firm directory
# ---------------------------------------------------------------------------

def crawl_designated(
    fetcher: PoliteFetcher,
    kind: str = "2",
    details: bool = False,
    limit: Optional[int] = None,
    progress: Optional[Callable[[str, int, Optional[int]], None]] = None,
) -> pd.DataFrame:
    """병역일터's directory of designated firms as a table.

    Columns: 업체명, 선정년도, 관할청, 채용유무, 업체코드; with `details` also 소재지,
    업종, 기업규모, 연구분야 and the six 배정·편입·복무 headcounts, at one more
    request per firm. `kind` is 1 산업기능요원, 2 전문연구요원, 3 승선근무예비역.
    `limit` stops after that many firms. `progress(stage, done, total)` is called
    after every page ("list") and every firm page ("details").

    `frame.attrs["stated_total"]` is the count the site states and
    `frame.attrs["warnings"]` says when the rows read do not add up to it.
    """
    kind = str(kind)
    if kind not in KINDS:
        raise RosterWebError(f"kind는 {', '.join(KINDS)} 중 하나여야 합니다.")
    if limit is not None and limit < 1:
        raise RosterWebError("limit은 1 이상이어야 합니다.")

    firms, seen, warnings = [], set(), []
    stated = None
    for index in range(1, MAX_PAGES + 1):
        page = fetcher.get(DIRECTORY_LIST, {
            "eopjong_gbcd": kind, "pageIndex": str(index), "pageUnit": str(PAGE_UNIT), "menu_id": "m_m6_1",
        })
        count = page_count(page)
        if count:
            stated = count[0]
        listed = parse_directory(page)
        fresh = [firm for firm in listed if firm["업체코드"] not in seen]
        seen.update(firm["업체코드"] for firm in fresh)
        firms.extend(fresh)
        if progress:
            progress("list", min(len(firms), limit or len(firms)), stated)
        if not fresh:  # an empty page, or the last page served again
            break
        if limit and len(firms) >= limit:
            break
        if (index >= count[2]) if count else (len(listed) < PAGE_UNIT):
            break
    else:
        warnings.append(f"{MAX_PAGES}쪽을 읽고도 끝나지 않아 중단했습니다.")

    complete = not (limit and len(firms) >= limit)
    if limit:
        firms = firms[:limit]
    if stated is None:
        warnings.append("병역일터가 밝힌 총 건수를 읽지 못해 행 수를 확인하지 못했습니다.")
    elif complete and len(firms) != stated:
        warnings.append(
            f"병역일터는 총 {stated}건이라고 밝혔지만 {len(firms)}건을 읽었습니다. "
            "수집 중 목록이 바뀌었거나 화면 구성이 달라졌을 수 있으니 다시 실행해 확인해 주세요."
        )

    if details:
        failures = 0
        for done, firm in enumerate(firms, start=1):
            try:
                firm.update(parse_firm(fetcher.get(DIRECTORY_VIEW, {
                    "menu_id": "m_m6", "byjjeopche_cd": firm["업체코드"], "eopjong_gbcd": kind,
                })))
                failures = 0
            except FetchError as exc:
                failures += 1
                warnings.append(f"{firm['업체명']}: 상세 정보를 읽지 못했습니다 ({exc})")
                if failures >= MAX_DETAIL_FAILURES:  # the site is down or refusing: stop asking
                    warnings.append(f"연속 {failures}회 실패하여 상세 정보 수집을 {done}번째 업체에서 중단했습니다.")
                    break
            if progress:
                progress("details", done, len(firms))

    columns = [*DIRECTORY_COLUMNS, *(DETAIL_COLUMNS if details else ())]
    frame = pd.DataFrame(firms, columns=columns, dtype=str).fillna("")
    frame.attrs["stated_total"] = stated
    frame.attrs["warnings"] = warnings
    return frame


# ---------------------------------------------------------------------------
# CLI (firm-roster find / fetch / designated)
# ---------------------------------------------------------------------------

def make_fetcher() -> PoliteFetcher:
    return PoliteFetcher()


def default_designated_path(today: Optional[date] = None) -> Path:
    return roster.data_dir() / f"{roster.DESIGNATED_PREFIX}{(today or date.today()).isoformat()}.csv"


def _not_posted(year: Optional[int], posts: list[Announcement]) -> str:
    newest = pick_roster_announcement(posts)
    known = f" The newest one there is the {newest.year} list ({newest.posted})." if newest else ""
    if year is None:
        return f"No 전문연구요원 인원배정 notice by 병무청 was found on 병역일터.{known}"
    return f"The {year} list is not on 병역일터 yet.{known}"


def _print_post(post: Announcement) -> None:
    print(f"{post.title}  ({post.office}, {post.posted})")
    print(f"  {post.url}")
    for attachment in post.attachments:
        size = f" ({attachment.size})" if attachment.size else ""
        print(f"  Attachment: {attachment.name}{size}")
    if not post.attachments:
        print("  No attachment.")


def _find(fetcher: PoliteFetcher, args) -> int:
    posts = find_announcements(fetcher, pages=SEARCH_PAGES)
    print(f'병역일터 공지사항, 제목 "{ROSTER_KEYWORD}": {len(posts)} posts (* = the official list)')
    for post in posts:
        print(f"{'*' if post.official else ' '} {post.posted}  {post.office}  {post.title}")
    chosen = pick_roster_announcement(posts, args.year)
    if chosen is None:
        print(_not_posted(args.year, posts))
        return 1
    print()
    _print_post(announcement_detail(fetcher, chosen.post_id))
    return 0


def _fetch(fetcher: PoliteFetcher, args) -> int:
    posts = find_announcements(fetcher, pages=SEARCH_PAGES)
    chosen = pick_roster_announcement(posts, args.year)
    if chosen is None:
        print(_not_posted(args.year, posts))
        return 1
    post = announcement_detail(fetcher, chosen.post_id)
    year = chosen.year
    _print_post(post)
    attachment = pick_roster_attachment(post.attachments)
    if attachment is None:
        raise RosterWebError("이 게시물에는 내려받을 수 있는 명단 첨부 파일이 없습니다.")
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else roster.data_dir() / "uploads"
    target = out_dir / safe_filename(attachment.name)

    if args.do_import:
        existing = roster.data_dir() / roster.roster_filename(year)
        if existing.exists():
            print(f"data/{existing.name} is already there, so the {year} list was not downloaded again.")
            print(f"To replace it: firm-roster fetch --year {year}, then "
                  f"firm-roster import <the downloaded file> --year {year} --overwrite")
            return 0
    if args.dry_run:
        print(f"Dry run: would download {attachment.name} to {target}"
              + (f" and import it as the {year} list." if args.do_import else "."))
        return 0

    path = download_roster(fetcher, attachment, out_dir)
    print(f"Downloaded {path} ({path.stat().st_size:,} bytes). Source: 병무청, {post.url}")
    if not args.do_import:
        return 0
    if path.suffix.lower() not in IMPORTABLE_SUFFIXES:
        print(f"{path.name} cannot be imported as it is. Convert it to PDF or CSV, then run: "
              f"firm-roster import <file> --year {year}")
        return 1
    result = roster.import_roster(path, year=year)
    print(f"Imported {result.roster.rows} firms into data/{result.roster.name}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    if result.diff:
        roster._print_diff(result.diff)
    print(f"Active list: {roster.active_roster_name()}")
    return 0


def _designated(fetcher: PoliteFetcher, args) -> int:
    output = Path(args.output).expanduser() if args.output else default_designated_path()

    def progress(stage: str, done: int, total: Optional[int]) -> None:
        if stage == "list":
            print(f"  directory: {done} of {total if total is not None else '?'} firms", file=sys.stderr)
        elif done == 1 or done % 25 == 0 or done == total:
            minutes = (total - done) * fetcher.delay / 60
            print(f"  firm pages: {done} of {total} (about {minutes:.0f} min left)", file=sys.stderr)

    frame = crawl_designated(fetcher, details=args.details, limit=args.limit, progress=progress)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    stated = frame.attrs.get("stated_total")
    print(f"Wrote {len(frame)} firm{'' if len(frame) == 1 else 's'} to {output}"
          + (f" (병역일터 lists {stated})" if stated is not None else ""))
    for warning in frame.attrs.get("warnings", []):
        print(f"Warning: {warning}")
    print(f"Requests sent: {fetcher.requests_made}. Source: 병무청 병역일터 병역지정업체 검색, {DIRECTORY_LIST}")
    return 0


def run_command(args) -> int:
    """`firm-roster find`, `fetch` and `designated`, called from `roster.main`."""
    commands = {"find": _find, "fetch": _fetch, "designated": _designated}
    try:
        return commands[args.command](make_fetcher(), args)
    except FetchError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
