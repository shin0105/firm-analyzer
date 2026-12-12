#!/usr/bin/env python3
"""Tests for the 병역일터 reader: the list's notice, its attachment and the designated-firm directory.

No network: a fake session answers from inline pages shaped like the site's.
"""

import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.core import roster, roster_web  # noqa: E402
from firm_analyzer.utils.polite_fetch import FetchError, PoliteFetcher  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


# --- Pages shaped like 병역일터's ----------------------------------------------------

def board_row(post_id, title, office="병무청", posted="2025-12-30", has_file=True, link_text=None, stamp="`20251230100500"):
    icon = '<img src="../images/common/icon_file.gif" alt="다운로드" />' if has_file else ""
    return f"""
        <tr>
            <th scope="row">9</th>
            <td class="title t-alignLt pl10px">
                 <a href="##" onClick="javascript:fnBoardView('m_m8_6','13','{post_id}','1','전문연구요원 인원배정','1','10','{title}{stamp}');">
                    {link_text or title}
                 </a>
            </td>
            <td>{office}
            </td>
            <td>{posted}</td>
            <td> {icon}</td>
            <td id="gspjemok_nm" name="gspjemok_nm">2821</td>
        </tr>"""


def board_page(rows, total=None, page=1, last=1):
    return f"""<html><body>
        <div class="topics">총 게시물 : {total if total is not None else len(rows)}건 ({page}/{last} 페이지)</div>
        <table><thead><tr><th scope="col">번호</th><th scope="col">제목</th><th scope="col">지방청</th>
        <th scope="col">작성일</th><th scope="col">첨부</th><th scope="col">조회수</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table></body></html>"""


POSTS = [
    board_row("2001900001", "(경인청) 2027년 현역 인원배정 관련 안내", office="경인청", posted="2026-12-05"),
    board_row("2001900002", "2027년도 산업기능요원 인원배정 결과", posted="2026-12-01"),
    board_row("2001828255", "(공지) 2026년도 전문연구요원 인원배정", posted="2025-12-30"),
    board_row("2001479725", "2025년도 전문연구요원 인원배정 안내", posted="2024-12-31", stamp=""),
    board_row("2000689842", "2024년 전문연구요원 인원배정 안내", posted="2023-12-29", has_file=False),
]


def view_page(title="(공지) 2026년도 전문연구요원 인원배정", office="병무청", files=None):
    files = [("3", "2026년 전문연구요원 인원배정 결과.pdf", "734KB")] if files is None else files
    links = "".join(
        f"""<a href="/caisBYIS/comm/cbfile/downloadCbfile.do;jsessionid=ABC123.node1?ilryeon_no=2001828255&amp;cheombu_sn={sn}" title="{name} 파일다운로드">
            <img src="/caisBYIS/images/icon/file_pdf.gif" align="middle" alt="pdf파일"/>
            {name}
            </a> ({size})<br/>"""
        for sn, name, size in files
    )
    return f"""<html><body><table class="brd_view">
        <tr><th scope="row" class="first">제목</th><td class="title" colspan="3">
            {title}
        </td></tr>
        <tr><th scope="row" class="first">작성자</th><td class="title" colspan="3">
            {office}
        </td></tr>
        <tr><th scope="row">작성일</th><td>2025-12-30</td><th scope="row">조회수</th><td>2822</td></tr>
        <tr><th scope="row" class="back02">첨부파일</th><td class="attach_file back02" colspan="3">{links}</td></tr>
        <tr><td class="context" colspan="4">결과를 알려드립니다.<br/><br/>○ 주요 내용<br/>  - 중견기업부설연구소 207명 배정</td></tr>
        </table></body></html>"""


def directory_row(code, name, year="2025", office="경인", hiring=""):
    return f"""
        <tr>
            <th scope="row" class="title t-alignLt pl20px"><a href="/caisBYIS/search/byjjecgeomsaekView.do?menu_id=m_m6&amp;pageIndex=1&amp;byjjeopche_cd={code}&amp;eopjong_gbcd=2&amp;gegyumo_cd=">{name}</a></th>
            <!--
                <td></td>
            -->
            <td>{year}</td>
            <td>{office}</td>
            <td>{hiring}</td>
        </tr>"""


def directory_page(rows, total, page=1, last=1):
    pager = f'<div class="topics">총 게시물 : {total:,}건 ({page}/{last} 페이지)</div>' if total is not None else ""
    return f"""<html><body>
        <table><tbody>
            <tr><th scope="row"><label for="eopche_nm">업체명</label></th><td><input type="text" name="eopche_nm"/></td>
                <th scope="row"><label for="juso">소재지</label></th><td><select name="sido_addr"></select></td></tr>
        </tbody></table>
        {pager}
        <table><thead><tr><th scope="col">업체명</th><th scope="col">선정년도</th><th scope="col">지방청</th>
        <th scope="col" class="last">채용유무</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table></body></html>"""


FIRMS = [
    directory_row("220250061", "(유)가나머티리얼 기업부설연구소"),
    directory_row("220220367", "(재)다라미생물센터", year="2022", office="전북"),
    directory_row("220270022", "(주)마바 &amp; 사아 연구소", year="2027", office="서울",
                  hiring='<img src="../images/icon.gif" alt="채용중" />'),
]

FIRM_PAGE = """<html><body>
    <table class="table_row"><tbody>
        <tr><th scope="row">업체명</th><td colspan="3">(유)가나머티리얼 기업부설연구소</td></tr>
        <tr><th scope="row">주소</th><td colspan="3">경기도 수원시 영통구 가나로 306, 1동 4층 (원천동)</td></tr>
        <tr><th scope="row">전화번호</th><td>031-000-1111</td><th scope="row">팩스번호</th><td>031-000-2222</td></tr>
    </tbody></table>
    <table class="table_row"><tbody>
        <tr><th scope="row">업종</th><td>벤처기업부설연구소</td><th scope="row">주생산물</th><td></td></tr>
        <tr><th scope="row">기업규모</th><td>중소기업</td><th scope="row">연구분야</th><td>화학</td></tr>
        <tr><th scope="row">현역배정인원</th><td>241명</td><th scope="row">보충역배정인원</th><td>9999명</td></tr>
        <tr><th scope="row">현역편입인원</th><td>0명</td><th scope="row">보충역편입인원</th><td>0명</td></tr>
        <tr><th scope="row">현역복무인원</th><td>1명</td><th scope="row">보충역복무인원</th><td>0명</td></tr>
    </tbody></table>
    <address>대표전화 : 1588-9090</address></body></html>"""


class FakeSession:
    """Answers GETs from `routes`: a list of (url part, answer), the first match wins.

    An answer is a page, (status, body), or a function of the request's params.
    robots.txt is a 404 unless a route says otherwise.
    """

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append((url, dict(params or {})))
        for part, answer in self.routes:
            if part in url:
                if callable(answer):
                    answer = answer(dict(params or {}))
                status, body = answer if isinstance(answer, tuple) else (200, answer)
                content = body if isinstance(body, bytes) else body.encode("utf-8")
                return SimpleNamespace(status_code=status, content=content)
        return SimpleNamespace(status_code=404, content=b"")

    def pages(self, part):
        return [call for call in self.calls if part in call[0]]


def fetcher_for(routes):
    session = FakeSession(routes)
    return PoliteFetcher(session=session, sleep=lambda seconds: None), session


def directory_in_pages(pages, total):
    """A directory route that serves `pages` by pageIndex and keeps serving the last one after that."""
    def answer(params):
        index = min(int(params["pageIndex"]), len(pages))
        return directory_page(pages[index - 1], total, index, len(pages))
    return answer


# --- The notice board --------------------------------------------------------------

def test_board_rows_are_read():
    posts = roster_web.parse_board(board_page(POSTS))
    assert [post.post_id for post in posts] == ["2001900001", "2001900002", "2001828255", "2001479725", "2000689842"]
    post = posts[2]
    assert post.title == "(공지) 2026년도 전문연구요원 인원배정"
    assert (post.office, post.posted, post.has_file) == ("병무청", "2025-12-30", True)
    assert post.url.endswith("boardView.do?menu_id=m_m8_6&tmpl_id=1&gesipan_gbcd=13&ilryeon_no=2001828255")
    assert posts[3].title == "2025년도 전문연구요원 인원배정 안내"  # no `timestamp part
    assert posts[4].has_file is False
    assert roster_web.page_count(board_page(POSTS, total=50, page=1, last=5)) == (50, 1, 5)


def test_the_whole_title_comes_from_the_link_call_not_the_shortened_text():
    row = board_row("2001", "(공지) 2026년도 전문연구요원 인원배정", link_text="(공지) 2026년도 전문연구요원 ...")
    assert roster_web.parse_board(board_page([row]))[0].title == "(공지) 2026년도 전문연구요원 인원배정"
    # A quote in the title breaks the call's arguments apart: the link text is used.
    quoted = board_row("2002", "'26년도 전문연구요원 인원배정", link_text="&#39;26년도 전문연구요원 인원배정")
    post = roster_web.parse_board(board_page([quoted]))[0]
    assert (post.post_id, post.title) == ("2002", "'26년도 전문연구요원 인원배정")


def test_only_the_post_by_the_agency_itself_is_the_official_list():
    posts = roster_web.parse_board(board_page(POSTS))
    assert [post.official for post in posts] == [False, False, True, True, True]
    assert [post.year for post in posts] == [None, None, 2026, 2025, 2024]
    # The title alone is not enough: a regional office may use it too.
    regional = roster_web.parse_board(board_page([
        board_row("1", "2027년도 전문연구요원 인원배정 관련 안내", office="서울청"),
    ]))[0]
    assert regional.year == 2027 and not regional.official


def test_the_newest_list_is_picked_unless_a_year_is_asked_for():
    posts = roster_web.parse_board(board_page(POSTS))
    assert roster_web.pick_roster_announcement(posts).post_id == "2001828255"
    assert roster_web.pick_roster_announcement(posts, 2025).post_id == "2001479725"
    assert roster_web.pick_roster_announcement(posts, 2024).post_id == "2000689842"
    assert roster_web.pick_roster_announcement(posts, 2027) is None  # not posted yet
    assert roster_web.pick_roster_announcement([]) is None


def test_search_sends_the_title_keyword_and_stops_at_the_last_page():
    pages = {"1": board_page(POSTS[:3], total=5, page=1, last=2), "2": board_page(POSTS[3:], total=5, page=2, last=2)}
    fetcher, session = fetcher_for([("boardList.do", lambda params: pages[params["pageIndex"]])])
    posts = roster_web.find_announcements(fetcher, pages=5)
    assert len(posts) == 5
    searches = session.pages("boardList.do")
    assert len(searches) == 2
    assert searches[0][1] == {
        "menu_id": "m_m8_6", "tmpl_id": "1", "gesipan_gbcd": "13",
        "searchCondition": "1", "searchKeyword": "전문연구요원 인원배정", "pageIndex": "1",
    }
    assert len(roster_web.find_announcements(fetcher)) == 3  # one page unless asked for more


def test_find_roster_announcement_returns_the_post_with_its_attachment_or_none():
    fetcher, session = fetcher_for([("boardList.do", board_page(POSTS)), ("boardView.do", view_page())])
    post = roster_web.find_roster_announcement(fetcher)
    assert (post.post_id, post.year, post.official) == ("2001828255", 2026, True)
    assert [item.name for item in post.attachments] == ["2026년 전문연구요원 인원배정 결과.pdf"]
    assert session.pages("boardView.do")[0][1]["ilryeon_no"] == "2001828255"

    assert roster_web.find_roster_announcement(fetcher, 2027) is None
    assert len(session.pages("boardView.do")) == 1  # nothing to open when it is not posted


# --- A post and its attachments ----------------------------------------------------

def test_post_page_gives_attachments_and_text():
    fetcher, _ = fetcher_for([("boardView.do", view_page(files=[
        ("3", "2026년 전문연구요원 인원배정 결과.pdf", "734KB"), ("4", "배정 기준.hwp", "58KB"),
    ]))])
    post = roster_web.announcement_detail(fetcher, "2001828255")
    assert (post.title, post.office, post.posted) == ("(공지) 2026년도 전문연구요원 인원배정", "병무청", "2025-12-30")
    assert post.has_file and len(post.attachments) == 2
    first = post.attachments[0]
    assert first.name == "2026년 전문연구요원 인원배정 결과.pdf" and first.size == "734KB"
    # Absolute, the session id dropped, &amp; decoded.
    assert first.url == ("https://work.mma.go.kr/caisBYIS/comm/cbfile/downloadCbfile.do"
                         "?ilryeon_no=2001828255&cheombu_sn=3")
    assert post.body.splitlines() == ["결과를 알려드립니다.", "", "○ 주요 내용", "- 중견기업부설연구소 207명 배정"]


def test_a_post_without_files_and_a_page_that_is_not_a_post():
    fetcher, _ = fetcher_for([("boardView.do", view_page(files=[]))])
    post = roster_web.announcement_detail(fetcher, "2001828255")
    assert post.attachments == [] and post.has_file is False

    gone, _ = fetcher_for([("boardView.do", "<html><script>alert('삭제된 게시물입니다.');</script></html>")])
    with pytest.raises(roster_web.RosterWebError, match="읽지 못했습니다"):
        roster_web.announcement_detail(gone, "2001828255")
    with pytest.raises(roster_web.RosterWebError, match="게시물 번호"):
        roster_web.announcement_detail(gone, "1 OR 1=1")


@pytest.mark.parametrize(
    "name, expected",
    [
        ("2026년 전문연구요원 인원배정 결과.pdf", "2026년_전문연구요원_인원배정_결과.pdf"),
        ("../../etc/cron.d/list.PDF", "list.pdf"),
        ("..\\..\\명단.csv", "명단.csv"),
        (".hidden.xlsx", "hidden.xlsx"),
        ('a<b>:"c"|d?*.hwp', "abcd.hwp"),
        ("x" * 300 + ".pdf", "x" * 100 + ".pdf"),
    ],
)
def test_safe_filename(name, expected):
    assert roster_web.safe_filename(name) == expected


@pytest.mark.parametrize("name", ["setup.exe", "list.pdf.exe", "명단", "", ".pdf", "macro.xlsm", "page.html"])
def test_safe_filename_refuses_other_types(name):
    with pytest.raises(roster_web.RosterWebError):
        roster_web.safe_filename(name)


def test_the_list_is_preferred_among_several_attachments():
    def attachment(name):
        return roster_web.Attachment(name=name, url="https://work.mma.go.kr/caisBYIS/x")

    files = [attachment("배정 기준.hwp"), attachment("참고자료.pdf"), attachment("2027년 전문연구요원 인원배정 결과.pdf"),
             attachment("setup.exe")]
    assert roster_web.pick_roster_attachment(files).name == "2027년 전문연구요원 인원배정 결과.pdf"
    assert roster_web.pick_roster_attachment(files[:2]).name == "참고자료.pdf"
    assert roster_web.pick_roster_attachment(files[:1]).name == "배정 기준.hwp"
    assert roster_web.pick_roster_attachment(files[3:]) is None


def test_download_saves_the_attachment_under_a_safe_name(tmp_path):
    fetcher, session = fetcher_for([("downloadCbfile.do", b"%PDF-1.7 list")])
    attachment = roster_web.Attachment(
        name="2026년 전문연구요원 인원배정 결과.pdf",
        url="https://work.mma.go.kr/caisBYIS/comm/cbfile/downloadCbfile.do?ilryeon_no=2001828255&cheombu_sn=3",
    )
    path = roster_web.download_roster(fetcher, attachment, tmp_path / "uploads")
    assert path == tmp_path / "uploads" / "2026년_전문연구요원_인원배정_결과.pdf"
    assert path.read_bytes() == b"%PDF-1.7 list"
    assert len(session.pages("downloadCbfile.do")) == 1


@pytest.mark.parametrize(
    "name, url, body, message",
    [
        ("list.exe", "https://work.mma.go.kr/caisBYIS/comm/cbfile/downloadCbfile.do?x=1", b"MZ", "내려받을 수 없는"),
        ("list.pdf", "https://example.com/caisBYIS/list.pdf", b"%PDF-1.7", "병역일터의 첨부 파일 주소가 아닙니다"),
        ("list.pdf", "http://work.mma.go.kr/caisBYIS/list.pdf", b"%PDF-1.7", "병역일터의 첨부 파일 주소가 아닙니다"),
        ("list.pdf", "https://work.mma.go.kr/caisBYIS/comm/cbfile/downloadCbfile.do?x=1",
         b"<html><script>alert('error')</script></html>", "다른 내용"),
        ("list.pdf", "https://work.mma.go.kr/caisBYIS/comm/cbfile/downloadCbfile.do?x=1", b"PK\x03\x04", "다른 내용"),
        ("list.csv", "https://work.mma.go.kr/caisBYIS/comm/cbfile/downloadCbfile.do?x=1", b"  <!DOCTYPE html>", "다른 내용"),
    ],
)
def test_download_refuses_what_is_not_a_list_from_the_site(tmp_path, name, url, body, message):
    fetcher, session = fetcher_for([("", body)])
    with pytest.raises(roster_web.RosterWebError, match=message):
        roster_web.download_roster(fetcher, roster_web.Attachment(name=name, url=url), tmp_path)
    assert list(tmp_path.iterdir()) == []


# --- The designated-firm directory -------------------------------------------------

def test_directory_rows_skip_the_search_form_and_the_commented_cell():
    firms = roster_web.parse_directory(directory_page(FIRMS, 1608, 1, 17))
    assert firms == [
        {"업체명": "(유)가나머티리얼 기업부설연구소", "선정년도": "2025", "관할청": "경인", "채용유무": "", "업체코드": "220250061"},
        {"업체명": "(재)다라미생물센터", "선정년도": "2022", "관할청": "전북", "채용유무": "", "업체코드": "220220367"},
        {"업체명": "(주)마바 & 사아 연구소", "선정년도": "2027", "관할청": "서울", "채용유무": "채용중", "업체코드": "220270022"},
    ]
    assert roster_web.page_count(directory_page(FIRMS, 1608, 1, 17)) == (1608, 1, 17)


def test_directory_is_read_page_by_page_until_the_last():
    fetcher, session = fetcher_for([("byjjecgeomsaek.do", directory_in_pages([FIRMS[:2], FIRMS[2:]], total=3))])
    seen = []
    frame = roster_web.crawl_designated(fetcher, progress=lambda *step: seen.append(step))
    assert list(frame.columns) == ["업체명", "선정년도", "관할청", "채용유무", "업체코드"]
    assert frame["업체코드"].tolist() == ["220250061", "220220367", "220270022"]
    assert frame.attrs == {"stated_total": 3, "warnings": []}
    requests = session.pages("byjjecgeomsaek.do")
    assert [call[1]["pageIndex"] for call in requests] == ["1", "2"]
    assert requests[0][1] == {"eopjong_gbcd": "2", "pageIndex": "1", "pageUnit": "100", "menu_id": "m_m6_1"}
    assert seen == [("list", 2, 3), ("list", 3, 3)]


def test_directory_warns_when_rows_do_not_add_up_to_the_stated_total():
    fetcher, _ = fetcher_for([("byjjecgeomsaek.do", directory_in_pages([FIRMS[:2], FIRMS[2:]], total=4))])
    frame = roster_web.crawl_designated(fetcher)
    assert len(frame) == 3 and frame.attrs["stated_total"] == 4
    assert len(frame.attrs["warnings"]) == 1 and "4건" in frame.attrs["warnings"][0] and "3건" in frame.attrs["warnings"][0]


def test_directory_limit_stops_early_without_a_count_warning():
    fetcher, session = fetcher_for([("byjjecgeomsaek.do", directory_in_pages([FIRMS[:2], FIRMS[2:]], total=3))])
    frame = roster_web.crawl_designated(fetcher, limit=1)
    assert frame["업체명"].tolist() == ["(유)가나머티리얼 기업부설연구소"]
    assert frame.attrs["warnings"] == [] and len(session.pages("byjjecgeomsaek.do")) == 1


def test_directory_without_a_pager_stops_when_a_page_repeats():
    page = directory_page([directory_row(str(220250000 + n), f"(주)가{n} 연구소") for n in range(100)], total=None)
    fetcher, session = fetcher_for([("byjjecgeomsaek.do", page)])
    frame = roster_web.crawl_designated(fetcher)
    assert len(frame) == 100 and len(session.pages("byjjecgeomsaek.do")) == 2
    assert any("총 건수" in warning for warning in frame.attrs["warnings"])


def test_directory_refuses_an_unknown_kind_or_limit():
    fetcher, session = fetcher_for([])
    with pytest.raises(roster_web.RosterWebError):
        roster_web.crawl_designated(fetcher, kind="9")
    with pytest.raises(roster_web.RosterWebError):
        roster_web.crawl_designated(fetcher, limit=0)
    assert session.calls == []


def test_details_add_the_firm_page_without_phone_or_fax():
    assert roster_web.parse_firm(FIRM_PAGE) == {
        "소재지": "경기도 수원시 영통구 가나로 306, 1동 4층 (원천동)",
        "업종": "벤처기업부설연구소", "기업규모": "중소기업", "연구분야": "화학",
        "현역배정인원": "241", "보충역배정인원": "9999", "현역편입인원": "0", "보충역편입인원": "0",
        "현역복무인원": "1", "보충역복무인원": "0",
    }
    fetcher, session = fetcher_for([
        ("byjjecgeomsaekView.do", FIRM_PAGE),
        ("byjjecgeomsaek.do", directory_page(FIRMS, 3)),
    ])
    frame = roster_web.crawl_designated(fetcher, details=True)
    assert list(frame.columns) == [
        "업체명", "선정년도", "관할청", "채용유무", "업체코드", "소재지", "업종", "기업규모", "연구분야",
        "현역배정인원", "보충역배정인원", "현역편입인원", "보충역편입인원", "현역복무인원", "보충역복무인원",
    ]
    assert frame["현역배정인원"].tolist() == ["241"] * 3
    views = session.pages("byjjecgeomsaekView.do")
    assert [call[1] for call in views][0] == {"menu_id": "m_m6", "byjjeopche_cd": "220250061", "eopjong_gbcd": "2"}
    assert len(views) == 3

    everything = frame.to_csv() + repr(frame.attrs)
    for private in ("031-000-1111", "031-000-2222", "1588-9090", "전화", "팩스"):
        assert private not in everything


def test_details_skip_a_firm_page_that_fails_and_stop_after_three_in_a_row():
    def view(params):
        return (404, "") if params["byjjeopche_cd"] == "220220367" else FIRM_PAGE

    fetcher, _ = fetcher_for([("byjjecgeomsaekView.do", view), ("byjjecgeomsaek.do", directory_page(FIRMS, 3))])
    frame = roster_web.crawl_designated(fetcher, details=True)
    assert frame["소재지"].tolist()[1] == "" and frame["소재지"].tolist()[2].startswith("경기도")
    assert len(frame.attrs["warnings"]) == 1 and "(재)다라미생물센터" in frame.attrs["warnings"][0]

    rows = [directory_row(str(220250000 + n), f"(주)가{n} 연구소") for n in range(6)]
    refused, session = fetcher_for([("byjjecgeomsaekView.do", (403, "")), ("byjjecgeomsaek.do", directory_page(rows, 6))])
    frame = roster_web.crawl_designated(refused, details=True)
    assert len(session.pages("byjjecgeomsaekView.do")) == 3  # not six
    assert len(frame) == 6 and "중단" in frame.attrs["warnings"][-1]


# --- firm-roster find / fetch / designated -------------------------------------------

LIST_2027 = pd.DataFrame({
    "연번": ["1", "2", "3"],
    "업종구분": ["중소기업", "중소기업", "중견기업"],
    "업체명": ["(주)알파 기업부설연구소", "감마", "델타(주)"],
    "소재지": ["서울특별시 강남구", "서울특별시 중구", "경기도 성남시"],
    "27년 배정인원": ["3", "1", "2"],
    "관할청": ["서울", "서울", "경인"],
})


@pytest.fixture
def home(monkeypatch, tmp_path):
    """A throwaway project root with the 2026 list in data/ and an in-memory config."""
    (tmp_path / "data").mkdir()
    LIST_2027.rename(columns={"27년 배정인원": "26년 배정인원"}).iloc[:2].to_csv(
        tmp_path / "data" / "2026_전문연구요원_인원배정.csv", index=False)
    monkeypatch.setattr(roster, "BASE_DIR", tmp_path)
    config = {"data": {"roster": ""}, "categories": []}
    monkeypatch.setattr(roster, "load_config", lambda: config)
    monkeypatch.setattr(roster, "save_config", lambda new: config.update(new))
    return tmp_path, config


def use_site(monkeypatch, routes):
    fetcher, session = fetcher_for(routes)
    monkeypatch.setattr(roster_web, "make_fetcher", lambda: fetcher)
    return session


SITE_2026 = [
    ("boardList.do", board_page(POSTS)),
    ("boardView.do", view_page()),
    ("downloadCbfile.do", b"%PDF-1.7 list"),
]


def test_cli_find_prints_the_posts_and_the_official_attachment(home, monkeypatch, capsys):
    use_site(monkeypatch, SITE_2026)
    assert roster.main(["find"]) == 0
    out = capsys.readouterr().out
    assert "* 2025-12-30  병무청  (공지) 2026년도 전문연구요원 인원배정" in out
    assert "  2026-12-05  경인청  (경인청) 2027년 현역 인원배정 관련 안내" in out
    assert "Attachment: 2026년 전문연구요원 인원배정 결과.pdf (734KB)" in out
    assert "ilryeon_no=2001828255" in out


def test_cli_find_says_when_the_year_is_not_posted_yet(home, monkeypatch, capsys):
    session = use_site(monkeypatch, SITE_2026)
    assert roster.main(["find", "--year", "2027"]) == 1
    assert "The 2027 list is not on 병역일터 yet. The newest one there is the 2026 list" in capsys.readouterr().out
    assert session.pages("boardView.do") == []


def test_cli_fetch_dry_run_downloads_nothing(home, monkeypatch, capsys):
    root, _ = home
    session = use_site(monkeypatch, SITE_2026)
    assert roster.main(["fetch", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Dry run: would download 2026년 전문연구요원 인원배정 결과.pdf" in out
    assert str(root / "data" / "uploads" / "2026년_전문연구요원_인원배정_결과.pdf") in out
    assert session.pages("downloadCbfile.do") == []
    assert not (root / "data" / "uploads").exists()


def test_cli_fetch_downloads_to_uploads_or_the_given_directory(home, monkeypatch, capsys, tmp_path_factory):
    root, config = home
    session = use_site(monkeypatch, SITE_2026)
    assert roster.main(["fetch"]) == 0
    saved = root / "data" / "uploads" / "2026년_전문연구요원_인원배정_결과.pdf"
    assert saved.read_bytes() == b"%PDF-1.7 list"
    assert "Source: 병무청" in capsys.readouterr().out
    assert config["data"]["roster"] == ""  # downloaded, not imported

    elsewhere = tmp_path_factory.mktemp("elsewhere")
    assert roster.main(["fetch", "--out-dir", str(elsewhere)]) == 0
    assert (elsewhere / saved.name).exists()
    assert len(session.pages("downloadCbfile.do")) == 2


def test_cli_fetch_import_makes_the_new_list_active(home, monkeypatch, capsys):
    root, config = home
    use_site(monkeypatch, [
        ("boardList.do", board_page([board_row("2002000001", "2027년도 전문연구요원 인원배정", posted="2026-12-30"), *POSTS])),
        ("boardView.do", view_page("2027년도 전문연구요원 인원배정",
                                   files=[("1", "2027년 전문연구요원 인원배정 결과.csv", "12KB")])),
        ("downloadCbfile.do", LIST_2027.to_csv(index=False).encode("cp949")),
    ])
    assert roster.main(["fetch", "--import"]) == 0
    out = capsys.readouterr().out
    assert "Imported 3 firms into data/2027_전문연구요원_인원배정.csv" in out
    assert "+1 new, -0 removed, 2 in both" in out
    assert config["data"]["roster"] == "2027_전문연구요원_인원배정.csv"
    assert (root / "data" / "2027_전문연구요원_인원배정.csv").exists()


def test_cli_fetch_import_leaves_a_year_already_imported_alone(home, monkeypatch, capsys):
    session = use_site(monkeypatch, SITE_2026)
    assert roster.main(["fetch", "--import"]) == 0
    assert "already there" in capsys.readouterr().out
    assert session.pages("downloadCbfile.do") == []


def test_cli_fetch_without_a_usable_attachment_is_an_error(home, monkeypatch, capsys):
    use_site(monkeypatch, [("boardList.do", board_page(POSTS)), ("boardView.do", view_page(files=[]))])
    assert roster.main(["fetch"]) == 1
    assert "첨부 파일이 없습니다" in capsys.readouterr().err


def test_cli_designated_writes_a_csv(home, monkeypatch, capsys):
    root, _ = home
    use_site(monkeypatch, [
        ("byjjecgeomsaekView.do", FIRM_PAGE),
        ("byjjecgeomsaek.do", directory_page(FIRMS, 3)),
    ])
    out_csv = root / "out" / "sample.csv"
    assert roster.main(["designated", "-o", str(out_csv), "--details", "--limit", "2"]) == 0
    written = pd.read_csv(out_csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert written["업체명"].tolist() == ["(유)가나머티리얼 기업부설연구소", "(재)다라미생물센터"]
    assert written["소재지"].tolist()[0].startswith("경기도 수원시")
    assert "031-000" not in out_csv.read_text(encoding="utf-8-sig")
    out = capsys.readouterr().out
    assert "Wrote 2 firms" in out and "병역일터 lists 3" in out and "Source: 병무청" in out

    assert roster.main(["designated", "--details"]) == 0
    saved = roster_web.default_designated_path()
    assert saved.exists()
    # It has 업체명 and 소재지 like a list, but it is the directory: never offered as one.
    assert not roster.is_roster_file(saved)
    assert saved.name not in [item.name for item in roster.list_rosters()]
    assert roster_web.default_designated_path(date(2026, 12, 12)) == root / "data" / "designated_2026-12-12.csv"


def test_cli_reports_a_site_that_does_not_answer(home, monkeypatch, capsys):
    use_site(monkeypatch, [("boardList.do", (503, "busy"))])
    assert roster.main(["find"]) == 1
    assert "Error:" in capsys.readouterr().err


def test_robots_txt_is_obeyed(home, monkeypatch, capsys):
    use_site(monkeypatch, [("robots.txt", "User-agent: *\nDisallow: /caisBYIS/board/\n"), *SITE_2026])
    with pytest.raises(FetchError):
        roster_web.find_announcements(roster_web.make_fetcher())
    assert roster.main(["fetch"]) == 1
    assert "robots.txt" in capsys.readouterr().err


def test_roster_imports_without_the_network_code():
    code = (
        "import sys, firm_analyzer.core.roster\n"
        "loaded = [name for name in ('firm_analyzer.core.roster_web', 'firm_analyzer.utils.polite_fetch', 'requests')"
        " if name in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
