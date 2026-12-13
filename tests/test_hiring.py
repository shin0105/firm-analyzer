#!/usr/bin/env python3
"""Tests for the 채용 공고 crawler and its analysis (`firm_analyzer.hiring`).

Nothing here touches the network: the board pages are small fixtures written in
the shape of the real ones (invented firms and people), and the crawl runs
against fake boards. Covers the page readers of both boards, contact details
being left out, 직무·역량 labelling, joining postings to the 인원배정 list, the
store (merge, retention, figures), the CLI, `/api/hiring` and the static export.
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.core import names  # noqa: E402
from firm_analyzer.hiring import crawl as hiring_crawl  # noqa: E402
from firm_analyzer.hiring import roles, store, text  # noqa: E402
from firm_analyzer.hiring.match import FirmMatcher, load_aliases  # noqa: E402
from firm_analyzer.hiring.model import (  # noqa: E402
    TEXT_FIELDS, Posting, parse_career, parse_date, parse_education,
)
from firm_analyzer.hiring.sources import (  # noqa: E402
    MmaSource, regions, RndJobSource, short_location, source_info, SourceError,
)
from firm_analyzer.utils.polite_fetch import FetchError  # noqa: E402
from firm_analyzer.web import app as web  # noqa: E402

# ---------------------------------------------------------------------------
# Pages, in the shape the boards serve them
# ---------------------------------------------------------------------------

MMA_ROW = """
<tr>
  <th scope="row">{row}</th>
  <td class="title t-alignLt pl10px"><a href="/caisBYIS/search/cygonggogeomsaekView.do;jsessionid=AbC123!-1!-2?menu_id=m_m7_1&amp;pageUnit=10&amp;cygonggo_no={number}&amp;jbc_cd=&amp;byjjeopche_cd={firm}&amp;eopjong_gbcd=2&amp;eopche_nm=">{title}</a></td>
  <td style="text-align: left;">{company}
  </td>
  <td>{closes}</td>
  <td>{posted}</td>
  <td>112</td>
</tr>"""


def mma_list(rows, total):
    body = "".join(MMA_ROW.format(row=index, **row) for index, row in enumerate(rows, start=1))
    return (f'<div class="topics">총 게시물 : {total}건 (1/1 페이지)</div>'
            f"<table><thead><tr><th>번호</th><th>채용제목</th></tr></thead><tbody>{body}</tbody></table>")


MMA_ROWS = [
    {"number": "2000001", "firm": "220250001", "title": "초음파 의료기기-딥러닝 AI 연구",
     "company": "(주)가람 기업부설연구소", "closes": "2027-01-31", "posted": "2026-05-07"},
    {"number": "2000002", "firm": "220250002", "title": "우주감시 RF 엔지니어 채용(전문연)",
     "company": "(주)나래테크 기업부설연구소", "closes": "2026-12-23", "posted": "2026-12-09"},
]

MMA_DETAIL = """
<table class="table_row"><caption>채용공고</caption><tbody>
 <tr><th scope="row">채용공고</th><td>우주감시 RF 엔지니어 채용(전문연)</td></tr>
 <tr><th scope="row">등록일자</th><td>2026-12-09</td></tr>
</tbody></table>
<table class="table_row"><caption>병역지정업체정보</caption><tbody>
 <tr><th scope="row">업체명</th><td colspan="3">(주)나래테크 기업부설연구소
 </td></tr>
 <tr><th scope="row">업종</th><td>중소기업부설연구소</td><th scope="row">전화번호</th><td>010-1111-2222</td></tr>
 <tr><th scope="row">주소</th><td colspan="3">서울특별시 영등포구 당산로90 가나빌딩 203호 (당산동1가)</td></tr>
</tbody></table>
<table class="table_row"><caption>근무조건</caption><tbody>
 <tr><th scope="row">요원형태</th><td>현역</td><th scope="row">고용형태</th><td>전문연구요원</td></tr>
 <tr><th scope="row">자격요원</th><td>신입/경력</td><th scope="row">급여조건</th><td>4000~5000만원</td></tr>
 <tr><th scope="row">최종학력</th><td>대학 졸업예정 이상</td><th scope="row">전공계열</th><td>공학계열</td></tr>
 <tr><th scope="row">담당업무</th><td>우주감시 RF 엔지니어</td><th scope="row">전직자 채용가능</th><td>아니오</td></tr>
 <tr><th scope="row">모집인원</th><td>2명</td><th scope="row">교대근무</th><td>없음</td></tr>
</tbody></table>
<table class="table_row"><caption>우대사항 및 복리후생</caption><tbody>
 <tr><th scope="row">외국어</th><td>영어</td><th scope="row">자격증</th><td></td></tr>
</tbody></table>
<table class="table_row"><caption>접수방법</caption><tbody>
 <tr><th scope="row">접수기간</th><td>2026-12-23</td><th scope="row">접수방법</th><td>병역일터 이력서</td></tr>
</tbody></table>
<table class="table_row"><caption>담당자정보</caption><tbody>
 <tr><th scope="row">담당자</th><td>홍길*</td><th scope="row">참 고</th><td> </td></tr>
 <tr><th scope="row">전화번호</th><td>010-3333-4444</td><th scope="row">팩스번호</th><td>02-555-6666</td></tr>
</tbody></table>
<table class="table_row"><caption>비고 </caption><tbody><tr>
 <td>&lt;기업소개&gt;<br/>㈜나래테크는 위성을 발사한 스타트업입니다.<br/><br/>&lt;담당업무&gt;<br/>-우주감시 지상 관측소 구축<br/>-SDR 활용 RF 데이터 수집<br/><br/>&lt;자격요건&gt;<br/>-공학 분야 학사학위 이상<br/>-지상 안테나 및 RF 시스템 활용 경험<br/><br/>&lt;우대사항&gt;<br/>-Python 또는 MATLAB 활용 가능자<br/>-문의: 채용담당 hr@narae.example 010-7777-8888<br/><br/>&lt;개발환경&gt;<br/>-Kubernetes</td>
</tr></tbody></table>
"""

RND_CARD = """
<div class="job-card">
  <p class="company-name"><a href="javascript:alert('일반회원만 사용할 수 있습니다.');" class="heart_ico" title="관심기업"></a></p>
  <div class="card-brand">
    <div class="brand-mark"><div class="brand-logo">
        {company}
    </div></div>
    <div class="card-tags">
      <span class="card-tag tag--blue">{education}</span>
      <span class="card-tag tag--dark">{career}</span>
    </div>
    <p class="card-meta">
<span>서울&nbsp;서울&nbsp;</span> <span>{employment}</span>
    </p>
    <h2 class="card-title">
      <a href="/info/{view}?gno={number}&page=1&gtype=&gcnt=100"    title='{title}' >
        {title}
      </a>
      <a href="javascript:void(0)" onclick="jscrap('{number}')" class="scrap " title="스크랩"></a>
    </h2>
    <p class="card-sub">NCS직무표준 &gt; {field}</p>
    <p class="card-date">{dates}<span class="card-dday"></span></p>
  </div>
</div>"""


def rnd_card(**values):
    card = {"view": "sp_eview01.asp", "education": "대학원 석사졸업", "career": "무관", "employment": "병역특례",
            "field": "전기·전자 &gt; 반도체,&nbsp;임베디드 H/W", "dates": "2026.12.10~2027.02.28"}
    return RND_CARD.format(**{**card, **values})


def rnd_list(cards, total):
    return f'<p>현재 채용중인 게시물 <span class="num">{total}</span> 개</p>' + "".join(cards)


RND_DETAIL = """
<div class="notice_info_box">
 <div class="l_box">
  <div class="con con1"><p class="tit">지원자격</p>
   <dl class="info_list"><dt>경력</dt><dd><span class="fc_blue_lgt">신입</span> </dd></dl>
   <dl class="info_list"><dt>학력</dt><dd><span class="fc_blue_lgt">대학원 석사졸업 이상</span></dd></dl>
  </div>
  <div class="con con2"><p class="tit">근무조건</p>
   <dl class="info_list w_65"><dt>고용형태</dt><dd><span class="fc_blue_lgt">병역특례</span></dd></dl>
   <dl class="info_list w_65"><dt>급여조건</dt><dd>4,000만원 ~ 4,200만원</dd></dl>
   <dl class="info_list w_65"><dt>지역</dt><dd>서울(성동구)<br></dd></dl>
  </div>
  <div class="con con2"><p class="tit">모집분야 및 인원</p>
   <ul class="info_list2"><li>NCS직무표준 > 정보통신(ICT) > 데이터분석,&nbsp;기타</li><li>1명 모집</li></ul>
  </div>
  <div class="con con2"><p class="tit">접수기간 및 방법</p>
   <dl class="info_list w_65"><dt>접수기간</dt>
    <dd><ul class="abs_bull"><li><span class="abs">시작일</span>2026.12.08</li><li><span class="abs">마감일</span>2027.03.31</li></ul></dd></dl>
  </div>
 </div>
 <div class="r_box"><div class="company_box"><p class="name">주식회사 다온</p>
  <dl class="info_list"><dt>사원수</dt><dd>63명</dd></dl>
  <div class="con apply_btn_wrap"><a class="apply_btn hmpg">홈페이지 지원하기</a></div>
 </div></div>
</div>
<ul class="basic_tab tab_2p"><li>상세요강</li></ul>
<div class="basic_tab_con">
 <div style="max-width:850px"><img src="data:image/png;base64,AAAA">
  <p>다온은 빅데이터와 인공지능으로 문제를 해결합니다. Kubernetes 위에서 일합니다.</p>
  {free}
 </div>
 <div class="sub_each2 row1"><p class="sub_tit2">담당업무</p><div class="pl_22 vin_dtl"><ul><li>{form_duties}</li></ul></div></div>
 <div class="sub_each2 row1"><p class="sub_tit2">자격사항</p><div class="pl_22 vin_dtl"><ul><li>{form_requirements}</li></ul></div></div>
 <div class="sub_each2 row1"><p class="sub_tit2">우대사항</p><div class="pl_22 vin_dtl"><ul><li></li></ul></div></div>
 <div class="sub_each2 row1"><p class="sub_tit2">전형절차</p><div class="pl_22 vin_dtl"><ul><li><span>서류전형</span></li></ul></div></div>
</div>
<div class="con apply_btn_wrap"><a class="apply_btn">지원하기</a></div>
"""
RND_FREE = """
  <h3>담당업무</h3><ul><li>LLM 에이전트 설계 및 개발</li><li>RAG 검색 품질 개선</li></ul>
  <h3>자격요건</h3><ul><li>석사 이상</li><li>Python 개발 경험</li></ul>
  <h3>우대사항</h3><ul><li>논문 게재 경험</li></ul>
  <h3>전형절차</h3><p>서류 - 면접 - 최종합격 (문의 recruit@daon.example)</p>
"""


class FakeFetcher:
    """Hands out prepared pages by address and counts what was asked for."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []
        self.requests_made = 0

    def get(self, url, params=None):
        self.calls.append((url, dict(params or {})))
        self.requests_made += 1
        page = self.pages(url, params or {}) if callable(self.pages) else self.pages.get(url)
        if page is None:
            raise FetchError(f"no page for {url}")
        return page


# ---------------------------------------------------------------------------
# text
# ---------------------------------------------------------------------------

def test_links_lose_their_session_id():
    link = "/a/view.do;jsessionid=XyZ!-1!22?menu_id=m_m7_1&amp;cygonggo_no=7"
    assert text.strip_session(link) == "/a/view.do?menu_id=m_m7_1&cygonggo_no=7"


def test_pages_become_lines_without_scripts_or_images():
    markup = ('<div>첫 줄<br/>둘째&nbsp;줄</div><script>var a = "숨김";</script><!-- 주석 -->'
              '<p>셋째 <b>줄</b></p><img src="data:image/png;base64,AAAA"><style>p{}</style>')
    assert text.to_lines(markup) == ["첫 줄", "둘째 줄", "셋째 줄"]
    # A block starts a line as well as ending one: a heading in a span, then its list.
    assert text.to_lines("<span>백엔드 엔지니어</span><div><span>이런 일을 해요</span><ul><li>API 개발</li><li>운영</li></ul></div>") == [
        "백엔드 엔지니어", "이런 일을 해요", "API 개발", "운영"]


@pytest.mark.parametrize("raw, expected", [
    ("문의 02-123-4567 로 주세요", "문의 로 주세요"),
    ("휴대폰 010 1234 5678", "휴대폰"),
    ("메일 hr.team+job@firm.co.kr 로 접수", "메일 로 접수"),
    ("대표번호 1588-1234", "대표번호"),
    ("연봉 4000~5000만원, 2026-12-23 마감", "연봉 4000~5000만원, 2026-12-23 마감"),  # not a phone number
])
def test_scrub_removes_phone_numbers_and_addresses(raw, expected):
    assert text.scrub(raw) == expected


@pytest.mark.parametrize("line, kind", [
    ("<담당업무>", "duties"),
    ("■ 주요 업무", "duties"),
    ("[자격요건]", "requirements"),
    ("2. 지원자격", "requirements"),
    ("우대사항", "preferred"),
    ("Requirements", "requirements"),
    ("Minimum Qualifications", "requirements"),
    ("Preferred Qualifications", "preferred"),  # the word that comes first names the section
    ("자격요건 및 우대사항", "requirements"),
    ("Key Responsibilities", "duties"),
    ("What you'll do", "duties"),
    ("합류하시면 함께 할 업무", "duties"),
    ("이런 분과 함께하고 싶어요", "requirements"),
    ("이런 경험이 있다면 더 좋아요", "preferred"),
    ("주요 업무 (이런 업무를 수행합니다)", "duties"),  # the words in brackets explain the heading
    ("자격 요건 (이런 분이 필요합니다)", "requirements"),
    ("우대 사항 (이런 분은 꼭 모시고 싶습니다)", "preferred"),
    ("[이런 업무를 담당합니다]", "duties"),
    ("[이런 분들을 찾고 있습니다]", "requirements"),
    ("[이런 분들이면 더 좋습니다]", "preferred"),
    ("다음 경험이 있는 분을 찾고 있어요", "requirements"),
    ("다음 경험이 있으면 더 좋아요", "preferred"),
    ("Nice to have", "preferred"),
    ("전형절차", "other"),
    ("복리후생", "other"),
    ("담당업무를 수행하면서 여러 부서와 협업한 경험이 있는 분", None),  # a sentence, not a heading
    ("-SDR 활용 RF 데이터 수집", None),
])
def test_heading_kind(line, kind):
    assert text.heading_kind(line) == kind


def test_split_sections_reads_a_posting_by_its_own_headings():
    lines = [
        "회사 소개", "우리는 Kubernetes 를 씁니다.",
        "<담당업무>", "- 관측소 구축", "· + RF 데이터 수집", "",
        "[자격요건]", "1) 학사 이상", "2) 안테나 활용 경험",
        "우대사항", "- 영어 가능자", "- 문의: 02-123-4567", "- 담당자 메일 a@b.example",
        "전형절차", "- 서류전형", "- 면접",
    ]
    assert text.split_sections([line for line in lines if line]) == {
        "duties": ["관측소 구축", "RF 데이터 수집"],
        "requirements": ["학사 이상", "안테나 활용 경험"],
        "preferred": ["영어 가능자"],  # the contact lines are gone, and so is what follows 전형절차
    }


def test_split_sections_without_headings_guesses_nothing():
    assert text.split_sections(["연구원을 모집합니다.", "많은 지원 바랍니다."]) == {
        "duties": [], "requirements": [], "preferred": []}


def test_split_sections_caps_a_long_section():
    lines = ["담당업무", *[f"- 업무 {index} " + "가" * 300 for index in range(30)]]
    duties = text.split_sections(lines)["duties"]
    assert len(duties) == text.MAX_ITEMS and all(len(item) <= text.MAX_ITEM_CHARS for item in duties)


# ---------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("2026-12-23", "2026-12-23"), ("2026.12.10~2027.02.28", "2026-12-10"), ("2027년 1월 5일까지", "2027-01-05"),
    ("상시채용", None), ("", None), (None, None), ("2026-13-40", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("신입", "new"), ("경력 3년 이상", "experienced"), ("신입/경력", "both"), ("무관", "any"),
    ("경력무관", "any"), ("", None),
])
def test_parse_career(raw, expected):
    assert parse_career(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("대학원 석사졸업 이상", "master"), ("석사 또는 박사", "master"), ("박사", "doctor"),
    ("대학 졸업예정 이상", "bachelor"), ("대학교(4년) 졸업", "bachelor"), ("전문대 졸업", "associate"),
    ("고졸 이상", "high_school"), ("학력무관", "any"), ("", None),
])
def test_parse_education_takes_the_lowest_degree(raw, expected):
    assert parse_education(raw) == expected


def test_posting_round_trip_ignores_unknown_keys():
    posting = Posting(id="mma:1", source="mma", url="u", title="t", company="c", skills=["Python"])
    data = {**posting.to_dict(), "a_field_from_a_newer_version": 1}
    assert Posting.from_dict(data) == posting


# ---------------------------------------------------------------------------
# roles and skills
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("title, expected", [
    ("[가람] AI 에이전트 연구원(전문연구요원)", "ai_data"),
    ("NPU Architecture Engineer 모집", "semiconductor"),
    ("우주감시 RF 엔지니어 채용(전문연)", "electronics"),
    ("펌웨어 개발 전문연구요원", "embedded"),
    ("백엔드 개발자 (전문연구요원 가능)", "software"),
    ("신약 개발 연구원", "bio"),
    ("이차전지 소재 연구원", "chem_materials"),
    ("로봇 제어 엔지니어", "mechanical"),
    ("정보보안 취약점 분석", "security"),
    ("경영지원 총무 담당", "planning"),
    ("전문연구요원 모집", "other"),
    ("MAIN 연구원", "other"),  # AI inside another word is not AI
])
def test_classify_role_by_title(title, expected):
    assert roles.classify_role(title) == expected


def test_title_outweighs_the_body_and_ties_go_to_the_first_role():
    # One title hit (3) beats two body hits (1 each).
    assert roles.classify_role("펌웨어 엔지니어", "", "AI 모델과 딥러닝") == "embedded"
    # The board's 직무 line (2) beats one body hit (1).
    assert roles.classify_role("연구원 모집", "반도체", "AI 활용") == "semiconductor"
    # One hit each in the same place: the role listed first in job_roles.yml.
    assert roles.classify_role("AI 반도체 연구원") == "ai_data"


@pytest.mark.parametrize("title, body, expected", [
    # The job's name decides, whatever technology the rest of the posting talks about.
    ("AI Sales Manager", "LLM, 딥러닝, 머신러닝 모델을 만드는 회사입니다", "planning"),
    ("[물류운영] 물류운영팀 Manager", "로봇과 자동화 설비", "planning"),
    ("Technical Product Manager", "백엔드, 클라우드, DevOps", "planning"),
    ("HR 매니저 채용", "AI 인공지능", "planning"),
    ("Product Designer - Web", "프론트엔드 개발자와 협업", "design"),
    # A word that only resembles one is not a job name.
    ("데이터 인사이트 분석가", "데이터 분석", "ai_data"),
    ("RTL Designer", "Verilog 로 SoC 설계", "semiconductor"),
    ("UI 개발자", "프론트엔드", "software"),
    ("PM2.5 센서 연구원", "센서 신호처리", "electronics"),
    # A [tag] names the department; the job after it is what counts.
    ("[BD본부] 테크브릿지팀 DevOps 엔지니어", "쿠버네티스, 백엔드", "software"),
    ("[PM] Junior AI SW Project Manager", "AI 인공지능 딥러닝", "planning"),
    ("[영업] 수도권 담당 (신입)", "AI 인공지능 딥러닝", "planning"),
    # A title that lists several jobs is scored as a whole.
    ("2026 공개채용(서울연구소, ETC마케팅, 진천공장)", "의약품 제제 연구, 임상, 신약", "bio"),
    ("Business Development Manager, CLO", "3D 시뮬레이션 엔진", "planning"),
])
def test_a_job_name_in_the_title_decides_the_role(title, body, expected):
    assert roles.classify_role(title, "", body) == expected


def test_extract_skills_matches_whole_latin_words():
    found = roles.extract_skills(["JavaScript 와 Python, C++ 경험", "You can apply. 논문 실적 우대, RAG"])
    assert found[:3] == ["Python", "C/C++", "JavaScript/TypeScript"]  # in the file's order
    assert "Java" not in found          # not inside JavaScript
    assert not any("CAN" in skill for skill in found)  # the English word "can"
    assert roles.extract_skills(["", ""]) == []


def test_extract_tasks_reads_what_the_job_does():
    duties = ["LLM 에이전트 설계 및 구현", "검색 품질 평가와 성능 개선", "논문 작성"]
    assert roles.extract_tasks(duties) == [
        "설계", "소프트웨어·시스템 구현", "검증·평가", "성능 개선·최적화", "문서·논문·특허"]
    assert roles.extract_tasks([]) == [] and roles.extract_tasks(["함께 성장할 분"]) == []
    assert roles.task_names()[0] == "설계"


def test_shipped_roles_file_is_consistent():
    data = roles.load_roles()
    ids = [role["id"] for role in data["roles"]]
    assert len(ids) == len(set(ids)) and "other" not in ids
    assert list(roles.role_names())[-1] == "other"
    skill_names = [skill["name"] for skill in data["skills"]]
    assert len(skill_names) == len(set(skill_names))
    assert set(roles.skill_groups().values()) >= {"언어", "AI·데이터", "연구 역량"}


@pytest.mark.parametrize("content", [
    "roles: []\n",
    "roles:\n  - {id: a}\n",
    "roles:\n  - {id: other, keywords: [x]}\n",
    "roles:\n  - {id: a, keywords: [x]}\n  - {id: a, keywords: [y]}\n",
    "roles:\n  - {id: a, keywords: [x]}\nskills:\n  - {name: s}\n",
    "roles:\n  - {id: a, keywords: [x]}\ntasks:\n  - {match: [y]}\n",
])
def test_malformed_roles_file_is_refused(tmp_path, content):
    path = tmp_path / "roles.yml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(roles.RolesError):
        roles.load_roles(str(path))


def test_missing_roles_file_is_refused(tmp_path):
    with pytest.raises(roles.RolesError):
        roles.load_roles(str(tmp_path / "none.yml"))


# ---------------------------------------------------------------------------
# 병역일터
# ---------------------------------------------------------------------------

def test_mma_list_page():
    postings, total = MmaSource().parse_list(mma_list(MMA_ROWS, 51))
    assert total == 51
    assert [(p.id, p.company, p.title, p.posted, p.closes) for p in postings] == [
        ("mma:2000001", "(주)가람 기업부설연구소", "초음파 의료기기-딥러닝 AI 연구", "2026-05-07", "2027-01-31"),
        ("mma:2000002", "(주)나래테크 기업부설연구소", "우주감시 RF 엔지니어 채용(전문연)", "2026-12-09", "2026-12-23"),
    ]
    first = postings[0]
    assert first.senmun and first.source == "mma" and not first.detailed
    # The link is rebuilt from the posting's numbers: no session id, no search state.
    assert first.url == ("https://work.mma.go.kr/caisBYIS/search/cygonggogeomsaekView.do"
                         "?menu_id=m_m7_1&cygonggo_no=2000001&byjjeopche_cd=220250001&eopjong_gbcd=2")


def test_mma_listing_follows_pages_until_everything_is_read():
    pages = {1: mma_list(MMA_ROWS[:1], 2), 2: mma_list(MMA_ROWS[1:], 2)}
    fetcher = FakeFetcher(lambda url, params: pages.get(params["pageIndex"]))
    seen = []
    postings = MmaSource().list(fetcher, seen.append)
    assert [p.id for p in postings] == ["mma:2000001", "mma:2000002"]
    assert [call[1]["pageIndex"] for call in fetcher.calls] == [1, 2]
    assert all(call[1]["eopjong_gbcd"] == "2" for call in fetcher.calls)  # 전문연구요원 only
    assert len(seen) == 2


def test_mma_listing_stops_when_a_page_brings_nothing_new():
    fetcher = FakeFetcher(lambda url, params: mma_list(MMA_ROWS, 99))  # the count is off; pages repeat
    assert len(MmaSource().list(fetcher)) == 2
    assert len(fetcher.calls) == 2


def test_mma_listing_refuses_a_page_it_does_not_recognise():
    with pytest.raises(SourceError):
        MmaSource().list(FakeFetcher(lambda url, params: "<html>점검 중입니다</html>"))


def test_mma_posting_page_fills_the_posting_and_leaves_contacts_out():
    source = MmaSource()
    posting = source.parse_list(mma_list(MMA_ROWS, 2))[0][1]
    body = source.parse_detail(MMA_DETAIL, posting)

    assert posting.detailed
    assert (posting.company, posting.posted, posting.closes) == ("(주)나래테크 기업부설연구소", "2026-12-09", "2026-12-23")
    assert (posting.career, posting.education, posting.salary) == ("both", "bachelor", "4000~5000만원")
    assert (posting.employment, posting.headcount) == ("전문연구요원 · 현역", "2명")
    assert posting.location == "서울 영등포구"                # where, not the street address
    assert posting.field == "우주감시 RF 엔지니어 / 공학계열"
    assert posting.duties == ["우주감시 지상 관측소 구축", "SDR 활용 RF 데이터 수집"]
    assert posting.requirements == ["공학 분야 학사학위 이상", "지상 안테나 및 RF 시스템 활용 경험"]
    assert posting.preferred == ["Python 또는 MATLAB 활용 가능자"]

    # Neither the firm's number, the contact person's, nor the one in the free text.
    stored = json.dumps(posting.to_dict(), ensure_ascii=False)
    for secret in ("010-1111-2222", "010-3333-4444", "02-555-6666", "010-7777-8888", "narae.example", "홍길"):
        assert secret not in stored
    assert "010-3333-4444" not in body and "홍길" not in body


def test_mma_posting_without_remarks_uses_the_duty_field():
    page = MMA_DETAIL[:MMA_DETAIL.index('<table class="table_row"><caption>비고')]
    posting = Posting(id="mma:1", source="mma", url="u", title="t", company="c")
    MmaSource().parse_detail(page, posting)
    assert posting.duties == ["우주감시 RF 엔지니어"] and posting.requirements == []


def test_mma_posting_page_of_another_shape_is_refused():
    with pytest.raises(SourceError):
        MmaSource().parse_detail("<table><caption>안내</caption><tr><th>a</th><td>b</td></tr></table>",
                                 Posting(id="mma:1", source="mma", url="u", title="t", company="c"))


@pytest.mark.parametrize("address, expected", [
    ("서울특별시 영등포구 당산로90 가나빌딩", "서울 영등포구"),
    ("경기도 성남시 분당구 판교로 1", "경기 성남시"),
    ("충청북도 청주시 흥덕구", "충북 청주시"),
    ("세종특별자치시 한누리대로", "세종"),
    ("", None), ("Seoul", None),
])
def test_short_location(address, expected):
    assert short_location(address) == expected


# ---------------------------------------------------------------------------
# 알앤디잡
# ---------------------------------------------------------------------------

def test_rndjob_list_page():
    page = rnd_list([
        rnd_card(company="주식회사 다온", number="00172902", title="[다온] NPU Architecture Engineer 모집 (전문연구요원)"),
        rnd_card(company="(주)라온", number="00172777", title="연구원 모집", view="eview01_worknet.asp",
                 education="대학교(4년) 졸업", career="경력 2년", employment="정규직", dates="2026.12.01~채용시까지"),
        rnd_card(company="(주)광고", number="00170000", title="배너", view="banner.asp"),  # not a posting
    ], 63)
    postings, total, cards = RndJobSource().parse_list(page, senmun=True)
    assert (total, cards) == (63, 3)
    first, second = postings
    assert (first.id, first.company, first.title) == (
        "rndjob:00172902", "주식회사 다온", "[다온] NPU Architecture Engineer 모집 (전문연구요원)")
    assert first.url == "https://www.rndjob.or.kr/info/sp_eview01.asp?gno=00172902"
    assert (first.education, first.career, first.location, first.employment) == ("master", "any", "서울", "병역특례")
    assert first.field == "전기·전자 > 반도체, 임베디드 H/W"
    assert (first.posted, first.closes, first.senmun) == ("2026-12-10", "2027-02-28", True)
    # A 워크넷 relay keeps its own page name; an open-ended posting has no closing date.
    assert second.url == "https://www.rndjob.or.kr/info/eview01_worknet.asp?gno=00172777"
    assert (second.education, second.career, second.closes) == ("bachelor", "experienced", None)


def rnd_pages(senmun_cards, general_pages, general_total):
    def pages(url, params):
        if url.endswith("sp_rsch.asp"):
            return rnd_list(senmun_cards, len(senmun_cards)) if params["page"] == 1 else rnd_list([], len(senmun_cards))
        return rnd_list(general_pages.get(params["page"], []), general_total)
    return pages


def test_rndjob_reads_both_listings_and_the_senmun_row_wins():
    senmun = [rnd_card(company="주식회사 다온", number="1", title="전문연 채용")]
    general = {
        1: [rnd_card(company="주식회사 다온", number="1", title="전문연 채용", view="eview01.asp"),
            rnd_card(company="(주)라온", number="2", title="연구원", view="eview01_worknet.asp")],
        2: [rnd_card(company="(주)마루", number="3", title="개발자", view="eview01.asp")],
    }
    source = RndJobSource()
    source.page_size = 2
    fetcher = FakeFetcher(rnd_pages(senmun, general, 3))
    postings = {p.id: p for p in source.list(fetcher)}
    assert sorted(postings) == ["rndjob:1", "rndjob:2", "rndjob:3"]
    assert postings["rndjob:1"].senmun and postings["rndjob:1"].url.endswith("sp_eview01.asp?gno=1")
    assert not postings["rndjob:2"].senmun
    # One page of the 전문연구요원 listing, two of the general one (2 + 1 of 3).
    assert [(call[0].rsplit("/", 1)[-1], call[1]["page"]) for call in fetcher.calls] == [
        ("sp_rsch.asp", 1), ("entire_notice.asp", 1), ("entire_notice.asp", 2)]


def test_rndjob_can_skip_the_general_listing():
    fetcher = FakeFetcher(rnd_pages([rnd_card(company="다온", number="1", title="t")], {}, 0))
    assert len(RndJobSource(include_general=False).list(fetcher)) == 1
    assert all(call[0].endswith("sp_rsch.asp") for call in fetcher.calls)


def test_rndjob_refuses_cards_it_cannot_read():
    page = rnd_list(['<div class="job-card"><h2 class="title-renamed"><a href="/x">t</a></h2></div>'], 5)
    with pytest.raises(SourceError):
        RndJobSource().list(FakeFetcher(lambda url, params: page))
    with pytest.raises(SourceError):  # no count on the page at all
        RndJobSource().list(FakeFetcher(lambda url, params: "<html></html>"))


@pytest.mark.parametrize("cell, expected", [
    ("서울(성동구)<br>", "서울 성동구"),
    ("서울(동대문구)<br>서울(서초구)<br>", "서울 동대문구, 서울 서초구"),
    ("경남(창원시)<br>경남(창원시)<br>", "경남 창원시"),                    # the same region twice
    ("&#52649;&#48513;(&#52397;&#51452;&#49884; &#55141;&#45909;&#44396;)&lt;br&gt;", "충북 청주시 흥덕구"),  # a relayed posting
    ("전국", "전국"),
    ("<br>", None),
])
def test_rndjob_regions_are_written_like_the_other_board(cell, expected):
    assert regions(cell) == expected


def test_rndjob_headcount_of_zero_is_the_forms_default_not_a_fact():
    source = RndJobSource()
    posting = Posting(id="rndjob:9", source="rndjob", url="u", title="연구원", company="다온")
    page = RND_DETAIL.format(free=RND_FREE, form_duties="", form_requirements="")
    source.parse_detail(page.replace("<li>1명 모집</li>", "<li>0명 모집</li>"), posting)
    assert posting.headcount is None
    source.parse_detail(page.replace("<li>1명 모집</li>", "<li>10명 모집</li>"), posting)
    assert posting.headcount == "10명 모집"


def test_rndjob_posting_page_reads_the_firms_own_text():
    source = RndJobSource()
    posting = Posting(id="rndjob:9", source="rndjob", url="u", title="AI 에이전트 연구원", company="다온")
    body = source.parse_detail(RND_DETAIL.format(free=RND_FREE, form_duties="", form_requirements=""), posting)

    assert posting.detailed and posting.company == "주식회사 다온"
    assert (posting.career, posting.education, posting.employment) == ("new", "master", "병역특례")
    assert (posting.salary, posting.location, posting.headcount) == ("4,000만원 ~ 4,200만원", "서울 성동구", "1명 모집")
    assert (posting.posted, posting.closes) == ("2026-12-08", "2027-03-31")
    assert posting.field == "정보통신(ICT) > 데이터분석, 기타"
    assert posting.duties == ["LLM 에이전트 설계 및 개발", "RAG 검색 품질 개선"]
    assert posting.requirements == ["석사 이상", "Python 개발 경험"]
    assert posting.preferred == ["논문 게재 경험"]
    assert "base64" not in body and "빅데이터" in body
    assert "daon.example" not in json.dumps(posting.to_dict(), ensure_ascii=False)


def test_rndjob_posting_page_falls_back_to_the_boards_form():
    posting = Posting(id="rndjob:9", source="rndjob", url="u", title="연구원", company="다온")
    page = RND_DETAIL.format(free="<p>함께할 분을 찾습니다.</p>", form_duties="회로 설계 및 검증",
                             form_requirements="관련 전공 석사")
    RndJobSource().parse_detail(page, posting)
    assert (posting.duties, posting.requirements, posting.preferred) == (["회로 설계 및 검증"], ["관련 전공 석사"], [])


def test_rndjob_posting_page_of_another_shape_is_refused():
    with pytest.raises(SourceError):
        RndJobSource().parse_detail("<html>로그인이 필요합니다</html>",
                                    Posting(id="rndjob:9", source="rndjob", url="u", title="t", company="c"))


def test_source_info_names_both_boards_and_the_firms_own_pages():
    assert [(info["id"], info["name"]) for info in source_info()] == [
        ("mma", "병역일터"), ("rndjob", "알앤디잡"), ("careers", "업체 채용 페이지")]
    boards, own_pages = source_info()[:2], source_info()[2]
    assert all(info["home"].startswith("https://") and info["operator"] for info in boards)
    assert own_pages["home"] is None and own_pages["operator"] == "각 업체"


# ---------------------------------------------------------------------------
# Names and matching to the 인원배정 list
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("listed, company, lab, form", [
    ("어보브반도체(주) 서울연구소", "어보브반도체", "서울연구소", "주식회사"),
    ("㈜빅밸류 기업부설연구소", "빅밸류", "기업부설연구소", "주식회사"),
    ("Tmax R&D Center (주)티맥스소프트 연구소", "티맥스소프트", "Tmax R&D Center 연구소", "주식회사"),
    ("주식회사 다온", "다온", "", "주식회사"),
    ("일동 R&D 센터", "일동", "R&D 센터", None),
])
def test_split_firm_name(listed, company, lab, form):
    parts = names.split_firm_name(listed)
    assert (parts.company, parts.lab, parts.legal_form, parts.academic) == (company, lab, form, False)


def test_academic_names_are_kept_whole():
    parts = names.split_firm_name("서울대학교 반도체공동연구소")
    assert parts.academic and parts.company == "서울대학교 반도체공동연구소" and parts.lab == ""


LISTED = [
    "(주)빅밸류 부동산 빅데이터 연구소",
    "(주)이노스페이스 기업부설연구소", "(주)이노스페이스 청주연구소",
    "캐리마(주) 기업부설연구소",
    "서울대학교 반도체공동연구소", "서울대학교 자동화시스템공동연구소",
    "기업부설연구소 R&D Center Bazbiomedic",
]


@pytest.mark.parametrize("posted, expected", [
    ("(주)빅밸류 부동산 빅데이터 연구소", ["(주)빅밸류 부동산 빅데이터 연구소"]),          # the listed name itself
    ("㈜ 빅밸류  부동산빅데이터연구소", ["(주)빅밸류 부동산 빅데이터 연구소"]),           # spelling aside
    ("주식회사 빅밸류", ["(주)빅밸류 부동산 빅데이터 연구소"]),                            # the company
    ("빅밸류(주) 기술연구소", ["(주)빅밸류 부동산 빅데이터 연구소"]),                      # another lab name
    ("(주)이노스페이스", ["(주)이노스페이스 기업부설연구소", "(주)이노스페이스 청주연구소"]),  # every lab of it
    ("캐리", []),                                                                          # never a prefix
    ("캐리마", ["캐리마(주) 기업부설연구소"]),
    ("서울대학교", []),                                                                    # an institute, by whole name only
    ("서울대학교 반도체공동연구소", ["서울대학교 반도체공동연구소"]),
    ("삼성전자(주)", []),
    ("", []),
])
def test_firm_matcher(posted, expected):
    assert FirmMatcher(LISTED).match(posted) == expected


def test_aliases_join_names_no_rule_can(tmp_path):
    path = tmp_path / "hiring_aliases.csv"
    path.write_text("﻿게시_이름,명단_이름,근거\n"
                    "바즈바이오메딕(주),기업부설연구소 R&D Center Bazbiomedic,같은 이름의 음역\n"
                    "옛이름(주),명단에서 빠진 곳,사명 변경\n"
                    ",빈 줄,\n", encoding="utf-8")
    aliases = load_aliases(path)
    assert len(aliases) == 2
    matcher = FirmMatcher(LISTED, aliases)
    assert matcher.match("주식회사 바즈바이오메딕") == ["기업부설연구소 R&D Center Bazbiomedic"]
    assert matcher.match("옛이름(주)") == []  # an alias to a name that is not on the list
    assert load_aliases(tmp_path / "missing.csv") == {}


def test_shipped_alias_file_is_well_formed():
    from firm_analyzer.config import BASE_DIR

    header = (BASE_DIR / "data" / "hiring_aliases.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    assert header == "게시_이름,명단_이름,근거"


# ---------------------------------------------------------------------------
# store
# ---------------------------------------------------------------------------

def posting(number, source="mma", **values):
    base = {"id": f"{source}:{number}", "source": source, "url": f"https://example.invalid/{number}",
            "title": f"공고 {number}", "company": f"회사{number}"}
    return Posting(**{**base, **values})


NOW = "2026-12-12T10:00:00+09:00"
LATER = "2026-12-13T10:00:00+09:00"


def test_merge_keeps_first_seen_and_closes_what_left_the_board():
    first = store.merge([], [posting(1), posting(2)], {"mma"}, NOW)
    assert all((p.first_seen, p.last_seen, p.open) == (NOW, NOW, True) for p in first)

    second = {p.id: p for p in store.merge(first, [posting(2), posting(3)], {"mma"}, LATER)}
    assert (second["mma:1"].open, second["mma:1"].last_seen) == (False, NOW)       # gone from the board
    assert (second["mma:2"].first_seen, second["mma:2"].last_seen) == (NOW, LATER)  # seen again
    assert (second["mma:3"].first_seen, second["mma:3"].open) == (LATER, True)


def test_merge_leaves_an_unreachable_board_alone():
    stored = store.merge([], [posting(1), posting(2, source="rndjob")], {"mma", "rndjob"}, NOW)
    merged = {p.id: p for p in store.merge(stored, [posting(1)], {"mma"}, LATER)}  # rndjob was down
    assert merged["rndjob:2"].open and merged["rndjob:2"].last_seen == NOW


def test_merge_drops_closed_postings_after_the_retention_period():
    old = posting(1, first_seen="2026-01-01T10:00:00+09:00", last_seen="2026-01-02T10:00:00+09:00")
    recent = posting(2, first_seen="2026-11-01T10:00:00+09:00", last_seen="2026-11-20T10:00:00+09:00")
    merged = store.merge([old, recent], [], {"mma"}, NOW, retain_days=180)
    assert [(p.id, p.open) for p in merged] == [("mma:2", False)]
    assert [p.id for p in store.merge([old, recent], [], {"mma"}, NOW, retain_days=1000)] == ["mma:1", "mma:2"]


def test_merge_orders_open_first_then_newest():
    found = [posting(1, posted="2026-11-01"), posting(2, posted="2026-12-01"), posting(3)]
    closed = posting(4, posted="2026-12-10", last_seen=NOW)
    assert [p.id for p in store.merge([closed], found, {"mma"}, LATER)] == ["mma:2", "mma:1", "mma:3", "mma:4"]


def test_store_round_trip_and_unreadable_files(tmp_path):
    config = {"output": {"directory": str(tmp_path / "results")}}
    assert store.load_store(config) == store.empty_store()
    saved = {"schema": 1, "fetched_at": NOW, "sources": {}, "postings": [posting(1).to_dict()]}
    path = store.save_store(config, saved)
    assert path == tmp_path / "results" / "_hiring" / "postings.json"
    assert store.load_store(config) == saved
    assert store.load_postings(config) == [posting(1)]
    assert not list(path.parent.glob("*.tmp"))

    path.write_text("{ not json", encoding="utf-8")
    assert store.load_store(config) == store.empty_store()
    path.write_text('{"postings": "no"}', encoding="utf-8")
    assert store.load_store(config) == store.empty_store()


def test_public_posting_leaves_the_postings_own_sentences_out():
    row = posting(1, duties=["관측소 구축"], requirements=["학사"], preferred=["영어"], skills=["Python"]).to_dict()
    public = store.public_posting(row)
    assert not any(name in public for name in TEXT_FIELDS)
    assert (public["skills"], public["url"], public["title"]) == (["Python"], row["url"], row["title"])
    assert store.public_posting(row, excerpts=True) == row


def test_settings_fill_in_defaults():
    assert store.settings({}) == store.DEFAULTS and store.settings(None) == store.DEFAULTS
    assert store.settings({"hiring": {"retain_days": 30}})["retain_days"] == 30
    assert store.settings({"hiring": None})["public_excerpts"] is False


def test_statistics_count_roles_and_what_they_ask_for():
    rows = [
        posting(1, role="ai_data", senmun=True, detailed=True, skills=["Python", "PyTorch"], education="master",
                career="new", company="(주)가람", firms=["(주)가람 연구소"], tasks=["설계", "검증·평가"]),
        posting(2, role="ai_data", senmun=True, detailed=True, skills=["Python"], education="master",
                career="both", company="주식회사 가람", firms=["(주)가람 연구소"], tasks=["검증·평가"]),
        posting(3, role="ai_data", detailed=False, skills=["Rust"], education="bachelor", company="나래"),
        posting(4, role="software", senmun=True, detailed=True, skills=["Python"], company="다온",
                firms=["(주)다온 A연구소", "(주)다온 B연구소"]),
        posting(5, role=None, company="라온"),
        posting(6, role="bio", open=False, detailed=True, skills=["PCR"], company="마루"),
    ]
    stats = store.statistics([row.to_dict() for row in rows])
    assert (stats["open"], stats["closed"], stats["senmun"], stats["listed_firms"]) == (5, 1, 3, 3)
    assert [(role["id"], role["postings"]) for role in stats["roles"]] == [("ai_data", 3), ("software", 1), ("other", 1)]

    ai = stats["roles"][0]
    assert (ai["name"], ai["senmun"], ai["firms"], ai["detailed"]) == ("AI·데이터", 2, 2, 2)
    # Skills are counted where the posting's page was read; the list-only posting adds none.
    assert ai["skills"] == [{"name": "Python", "group": "언어", "count": 2},
                            {"name": "PyTorch", "group": "AI·데이터", "count": 1}]
    # What the job does, over the postings whose 담당업무 was found.
    assert (ai["with_duties"], ai["tasks"]) == (2, [{"name": "검증·평가", "count": 2}, {"name": "설계", "count": 1}])
    assert ai["education"] == {"master": 2, "bachelor": 1}
    assert ai["career"] == {"new": 1, "both": 1}
    assert stats["overall"]["skills"][0] == {"name": "Python", "group": "언어", "count": 3}
    assert stats["roles"][-1]["name"] == "기타"

    empty = store.statistics([])
    assert (empty["open"], empty["roles"], empty["overall"]["skills"]) == (0, [], [])


def test_by_firm_indexes_every_listed_name():
    rows = [posting(1, firms=["(주)다온 A연구소", "(주)다온 B연구소"]).to_dict(), posting(2).to_dict()]
    index = store.by_firm(rows)
    assert sorted(index) == ["다온a연구소", "다온b연구소"]
    assert index["다온a연구소"][0]["id"] == "mma:1"


# ---------------------------------------------------------------------------
# crawl
# ---------------------------------------------------------------------------

class FakeSource:
    """A board with fixed postings; `detail` fills text the way the real readers do."""

    operator = "테스트"
    home = "https://example.invalid/"

    def __init__(self, source_id, name, postings, bodies=None, fail=None, detail_fail=()):
        self.id, self.name = source_id, name
        self._postings = postings
        self._bodies = bodies or {}
        self._fail = fail
        self._detail_fail = set(detail_fail)
        self.details_read = []

    def list(self, fetcher, progress=None):
        if self._fail:
            raise self._fail
        return [Posting.from_dict(item.to_dict()) for item in self._postings]

    def detail(self, fetcher, item):
        self.details_read.append(item.id)
        if item.id in self._detail_fail:
            raise FetchError("posting page is down")
        item.duties = ["LLM 에이전트 구현"]
        item.requirements = ["Python 개발 경험"]
        item.detailed = True
        return self._bodies.get(item.id, "")


@pytest.fixture
def crawl_config(monkeypatch, tmp_path):
    monkeypatch.setattr(hiring_crawl, "listed_names", lambda config: list(LISTED))
    monkeypatch.setattr(hiring_crawl, "load_aliases", lambda: {})
    return {"output": {"directory": str(tmp_path / "results")}}


def boards():
    mma = FakeSource("mma", "병역일터", [
        posting(1, title="AI 에이전트 연구원", company="(주)빅밸류 부동산 빅데이터 연구소", senmun=True),
        posting(2, title="연구원 모집", company="명단에 없는 회사", senmun=True),
    ])
    rnd = FakeSource("rndjob", "알앤디잡", [
        posting(3, source="rndjob", title="백엔드 개발자", company="(주)이노스페이스"),
        posting(4, source="rndjob", title="영업 담당", company="아무 회사"),  # neither 전문연 nor on the list
    ])
    return mma, rnd


def run(config, sources, **options):
    return hiring_crawl.crawl(config, sources, FakeFetcher({}), progress=lambda line: None, **options)


def test_crawl_keeps_senmun_postings_and_those_of_listed_firms(crawl_config):
    mma, rnd = boards()
    result = run(crawl_config, [mma, rnd])
    rows = {row["id"]: row for row in result["postings"]}

    assert sorted(rows) == ["mma:1", "mma:2", "rndjob:3"]
    assert rows["mma:1"]["firms"] == ["(주)빅밸류 부동산 빅데이터 연구소"]
    assert rows["mma:2"]["firms"] == []
    assert rows["rndjob:3"]["firms"] == ["(주)이노스페이스 기업부설연구소", "(주)이노스페이스 청주연구소"]
    # Labelled from the title and from the sections the page gave.
    assert rows["mma:1"]["role"] == "ai_data" and "Python" in rows["mma:1"]["skills"]
    assert rows["mma:1"]["tasks"] == ["소프트웨어·시스템 구현"]
    assert rows["rndjob:3"]["role"] == "software" and rows["rndjob:3"]["detailed"]

    report = result["report"]
    assert report["sources"]["mma"] == {"fetched_at": result["fetched_at"], "ok": True, "listed": 2, "kept": 2, "error": None}
    assert (report["sources"]["rndjob"]["listed"], report["sources"]["rndjob"]["kept"]) == (2, 1)
    assert (report["detail_pages"], report["open"], report["closed"]) == (3, 3, 0)
    assert store.load_store(crawl_config)["postings"] == result["postings"]
    assert result["fetched_at"].endswith("+09:00")


def test_crawl_reads_a_posting_page_once(crawl_config):
    mma, rnd = boards()
    run(crawl_config, [mma, rnd])
    again_mma, again_rnd = boards()
    result = run(crawl_config, [again_mma, again_rnd])
    assert again_mma.details_read == again_rnd.details_read == []
    assert result["report"]["detail_pages"] == 0
    rows = {row["id"]: row for row in result["postings"]}
    assert rows["mma:1"]["duties"] == ["LLM 에이전트 구현"] and rows["mma:1"]["role"] == "ai_data"

    third_mma, third_rnd = boards()
    run(crawl_config, [third_mma, third_rnd], refresh_details=True)
    assert third_mma.details_read == ["mma:1", "mma:2"]


def test_crawl_labels_from_sections_not_from_the_rest_of_the_page(crawl_config):
    # The page mentions Kubernetes in the firm's introduction; the job's own sections do not.
    mma = FakeSource("mma", "병역일터", [posting(1, title="연구원", company="가", senmun=True)],
                     bodies={"mma:1": "우리 회사는 Kubernetes 와 Rust 를 씁니다"})
    row = run(crawl_config, [mma])["postings"][0]
    assert "Python" in row["skills"] and "Rust" not in row["skills"]


def test_the_boards_category_line_picks_the_role_but_is_not_a_skill(crawl_config):
    listed = posting(1, title="연구원 모집", company="가", senmun=True, field="정보통신 > 데이터분석, 임베디드 H/W")
    row = run(crawl_config, [FakeSource("mma", "병역일터", [listed])])["postings"][0]
    assert row["role"] == "ai_data"                      # 데이터분석 in the 직무 line
    assert row["skills"] == ["Python", "LLM", "RAG·에이전트", "실무 경험"]  # from the posting's own text only

    # Without the posting's page the line is all there is.
    unread = posting(2, source="rndjob", title="연구원 모집", company="나", senmun=True, field=listed.field)
    rows = run(crawl_config, [FakeSource("rndjob", "알앤디잡", [unread])], details="none")["postings"]
    assert next(row for row in rows if row["id"] == "rndjob:2")["skills"] == ["데이터 분석", "임베디드·펌웨어"]


def test_crawl_closes_postings_that_left_and_keeps_those_of_a_board_that_failed(crawl_config):
    mma, rnd = boards()
    first = run(crawl_config, [mma, rnd])

    mma_later = FakeSource("mma", "병역일터", [posting(1, title="AI 에이전트 연구원",
                                                     company="(주)빅밸류 부동산 빅데이터 연구소", senmun=True)])
    rnd_down = FakeSource("rndjob", "알앤디잡", [], fail=FetchError("503"))
    second = run(crawl_config, [mma_later, rnd_down])
    rows = {row["id"]: row for row in second["postings"]}

    assert rows["mma:2"]["open"] is False            # left 병역일터
    assert rows["rndjob:3"]["open"] is True          # 알앤디잡 could not be read: unchanged
    assert second["report"]["sources"]["rndjob"]["ok"] is False
    assert second["report"]["sources"]["rndjob"]["error"] == "503"
    # The stored state of the failed board is the last good one.
    assert second["sources"]["rndjob"] == first["sources"]["rndjob"]
    assert (second["report"]["open"], second["report"]["closed"]) == (2, 1)


def test_crawl_with_every_board_down_keeps_the_last_crawl_time(crawl_config):
    mma, rnd = boards()
    first = run(crawl_config, [mma, rnd])
    down = [FakeSource("mma", "병역일터", [], fail=SourceError("바뀜")),
            FakeSource("rndjob", "알앤디잡", [], fail=FetchError("503"))]
    second = run(crawl_config, down)
    assert second["fetched_at"] == first["fetched_at"]
    assert [row["open"] for row in second["postings"]] == [True, True, True]


def test_crawl_survives_a_posting_page_that_fails(crawl_config):
    mma = FakeSource("mma", "병역일터", [posting(1, title="펌웨어 개발", company="가", senmun=True)],
                     detail_fail=["mma:1"])
    result = run(crawl_config, [mma])
    row = result["postings"][0]
    assert (row["detailed"], row["role"], row["duties"]) == (False, "embedded", [])
    assert result["report"]["detail_failures"] == [{"id": "mma:1", "error": "posting page is down"}]
    # Not marked as read, so the next crawl tries the page again.
    retry = FakeSource("mma", "병역일터", [posting(1, title="펌웨어 개발", company="가", senmun=True)])
    run(crawl_config, [retry])
    assert retry.details_read == ["mma:1"]


def test_dry_run_and_list_only_read_no_posting_page(crawl_config):
    mma, rnd = boards()
    result = run(crawl_config, [mma, rnd], dry_run=True)
    assert mma.details_read == rnd.details_read == []
    assert "path" not in result["report"] and len(result["postings"]) == 3
    assert store.load_store(crawl_config) == store.empty_store()

    result = run(crawl_config, [mma, rnd], details="none")
    assert mma.details_read == [] and not any(row["detailed"] for row in result["postings"])
    assert store.load_store(crawl_config)["postings"]
    with pytest.raises(ValueError):
        run(crawl_config, [mma], details="everything")


def test_relabel_applies_an_edited_roles_file_without_reading_a_board(monkeypatch, crawl_config, tmp_path):
    mma = FakeSource("mma", "병역일터", [
        posting(1, title="연구원 모집", company="가", senmun=True),
        posting(2, title="연구원 모집", company="나", senmun=True),
    ])
    run(crawl_config, [mma])
    stored = store.load_store(crawl_config)
    # The second posting's page had no sections: it was labelled from the page, which is not kept.
    for name in TEXT_FIELDS:
        stored["postings"][1][name] = []
    stored["postings"][1]["skills"] = ["Rust"]
    store.save_store(crawl_config, stored)

    edited = tmp_path / "roles.yml"
    edited.write_text(
        "roles:\n  - {id: agents, name: 에이전트, keywords: [에이전트]}\n"
        "skills:\n  - {name: 파이썬, group: 언어, match: [Python]}\n"
        "tasks:\n  - {name: 만들기, match: [구현]}\n", encoding="utf-8")
    monkeypatch.setattr(roles, "ROLES_FILE", edited)
    roles.load_roles.cache_clear()
    try:
        assert hiring_crawl.relabel(crawl_config) == {"postings": 2, "changed": 1, "skipped": 1}
        first, second = store.load_store(crawl_config)["postings"]
        assert (first["role"], first["skills"], first["tasks"]) == ("agents", ["파이썬"], ["만들기"])
        assert second["skills"] == ["Rust"]
    finally:
        roles.load_roles.cache_clear()


def test_limit_caps_each_board(crawl_config):
    mma, rnd = boards()
    assert [row["id"] for row in run(crawl_config, [mma, rnd], limit=1)["postings"]] == ["mma:1", "rndjob:3"]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

@pytest.fixture
def cli(monkeypatch, crawl_config):
    monkeypatch.setattr(hiring_crawl, "load_config", lambda: crawl_config)
    monkeypatch.setattr(hiring_crawl, "all_sources", lambda include_general=True: list(boards()))
    monkeypatch.setattr(hiring_crawl, "PoliteFetcher", lambda delay=0: FakeFetcher({}))
    return crawl_config


def test_cli_crawl_then_stats_show_and_sources(cli, capsys):
    assert hiring_crawl.main(["stats"]) == 1  # nothing stored yet
    assert "firm-hiring crawl" in capsys.readouterr().err

    assert hiring_crawl.main(["crawl"]) == 0
    out = capsys.readouterr().out
    assert "[1/2] 병역일터: (주)빅밸류 부동산 빅데이터 연구소 · AI 에이전트 연구원" in out
    assert out.strip().splitlines()[-1].startswith("Summary: 3 open postings, 0 closed kept, 3 posting pages read")

    assert hiring_crawl.main(["stats"]) == 0
    out = capsys.readouterr().out
    assert "열린 공고 3건 (전문연구요원 2건), 명단 업체 3곳" in out and "AI·데이터" in out

    assert hiring_crawl.main(["stats", "--json"]) == 0
    figures = json.loads(capsys.readouterr().out)
    assert figures["open"] == 3 and figures["fetched_at"]

    assert hiring_crawl.main(["show", "빅밸류"]) == 0
    out = capsys.readouterr().out
    assert "[모집 중] AI 에이전트 연구원" in out and "- LLM 에이전트 구현" in out and "전문연구요원" in out

    assert hiring_crawl.main(["relabel"]) == 0
    assert capsys.readouterr().out.strip() == "Summary: 3 postings, 0 relabelled"
    assert hiring_crawl.main(["show", "어디에도 없는 이름"]) == 1

    assert hiring_crawl.main(["sources"]) == 0
    out = capsys.readouterr().out
    assert "병역일터" in out and "2건 보관 / 2건 게시" in out and "1건 보관 / 2건 게시" in out


def test_cli_crawl_options(cli, capsys):
    assert hiring_crawl.main(["crawl", "--source", "mma", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "알앤디잡" not in out and out.strip().endswith("(dry run, nothing written)")
    assert store.load_store(cli) == store.empty_store()


def test_cli_fails_only_when_every_board_failed(monkeypatch, cli, capsys):
    down = FakeSource("rndjob", "알앤디잡", [], fail=FetchError("503"))
    monkeypatch.setattr(hiring_crawl, "all_sources", lambda include_general=True: [boards()[0], down])
    assert hiring_crawl.main(["crawl"]) == 0
    assert "failed boards: rndjob" in capsys.readouterr().out
    monkeypatch.setattr(hiring_crawl, "all_sources", lambda include_general=True: [down])
    assert hiring_crawl.main(["crawl"]) == 1


# ---------------------------------------------------------------------------
# API and static export
# ---------------------------------------------------------------------------

def write_firm(root, category, name):
    firm_dir = root / category / name
    firm_dir.mkdir(parents=True)
    (firm_dir / "summary.md").write_text(f"### {name}\n\n**Address:** 서울\n\n로봇을 만듭니다.\n", encoding="utf-8")
    return firm_dir


@pytest.fixture
def hiring_site(monkeypatch, tmp_path):
    """A list of two firms with result folders, and three stored postings."""
    from firm_analyzer.core import roster

    data = tmp_path / "home" / "data"
    data.mkdir(parents=True)
    (data / "2026_전문연구요원_인원배정.csv").write_text(
        "업종구분,업체명,소재지,26년 배정인원\n중소기업,(주)가람 기업부설연구소,서울,3\n중소기업,(주)나래 연구소,서울,1\n",
        encoding="utf-8")
    monkeypatch.setattr(roster, "BASE_DIR", tmp_path / "home")

    root = tmp_path / "results"
    write_firm(root, "ai_ml", "(주)가람 기업부설연구소")
    write_firm(root, "general", "(주)나래 연구소")
    config = {
        "app": {"data_source": "csv"},
        "categories": [{"id": "ai_ml", "name": "AI", "color": "#000"}, {"id": "general", "name": "General", "color": "#111"}],
        "output": {"directory": str(root)},
    }
    rows = [
        posting(1, title="AI 연구원", company="(주)가람 기업부설연구소", senmun=True, role="ai_data", detailed=True,
                skills=["Python"], duties=["모델 개발"], requirements=["석사"], preferred=["논문"],
                firms=["(주)가람 기업부설연구소"], posted="2026-12-01", first_seen=NOW, last_seen=NOW),
        posting(2, source="rndjob", title="백엔드 개발자", company="주식회사 가람", role="software",
                firms=["(주)가람 기업부설연구소"], first_seen=NOW, last_seen=NOW),
        posting(3, title="마감된 공고", company="(주)나래 연구소", senmun=True, role="other", open=False,
                firms=["(주)나래 연구소"], first_seen=NOW, last_seen=NOW),
        posting(4, title="명단 밖 전문연 공고", company="다른 회사", senmun=True, role="bio", first_seen=NOW, last_seen=NOW),
    ]
    store.save_store(config, {
        "schema": 1, "fetched_at": NOW,
        "sources": {"mma": {"fetched_at": NOW, "ok": True, "listed": 3, "kept": 3, "error": None}},
        "postings": [row.to_dict() for row in rows],
    })
    monkeypatch.setattr(web, "load_config", lambda: config)
    web.app.config["TESTING"] = True
    return web.app.test_client(), config


def test_api_hiring_joins_postings_to_firm_pages(hiring_site):
    client, _ = hiring_site
    data = client.get("/api/hiring").get_json()

    assert data["fetched_at"] == NOW
    assert [(s["id"], s["fetched_at"], s["kept"]) for s in data["sources"]] == [
        ("mma", NOW, 3), ("rndjob", None, None), ("careers", None, None)]
    assert data["roles"][0] == {"id": "ai_data", "name": "AI·데이터"} and data["roles"][-1]["id"] == "other"
    assert (data["stats"]["open"], data["stats"]["closed"], data["stats"]["listed_firms"]) == (3, 1, 1)

    rows = {row["id"]: row for row in data["postings"]}
    page = {"name": "(주)가람 기업부설연구소", "category_id": "ai_ml"}
    assert rows["mma:1"]["firms"] == [page] and rows["rndjob:2"]["firms"] == [page]
    assert rows["mma:4"]["firms"] == []
    assert rows["mma:1"]["duties"] == ["모델 개발"]  # the local app shows the text


def test_api_hiring_is_empty_before_the_first_crawl(monkeypatch, tmp_path):
    config = {"categories": [{"id": "general", "name": "General"}], "output": {"directory": str(tmp_path / "none")}}
    monkeypatch.setattr(web, "load_config", lambda: config)
    data = web.app.test_client().get("/api/hiring").get_json()
    assert (data["fetched_at"], data["postings"], data["stats"]["open"]) == (None, [], 0)
    assert [source["id"] for source in data["sources"]] == ["mma", "rndjob", "careers"]


def test_firm_rows_count_open_postings_and_the_summary_says_when_they_were_read(hiring_site):
    client, _ = hiring_site
    firms = {firm["name"]: firm["postings"] for firm in client.get("/api/firms").get_json()["firms"]}
    assert firms == {"(주)가람 기업부설연구소": 2, "(주)나래 연구소": 0}  # the closed one is not counted
    updated = client.get("/api/results/summary").get_json()["overview"]["updated"]
    assert updated == {"profiles": None, "hiring": NOW, "snapshot": None}


def test_static_site_publishes_postings_without_their_text(hiring_site, tmp_path):
    from firm_analyzer.web import static_site

    client, config = hiring_site
    out = tmp_path / "site"
    result = static_site.export_site(out)
    published = json.loads((out / "data" / "hiring.json").read_text(encoding="utf-8"))

    assert (result["postings"], result["hiring_fetched_at"]) == (4, NOW)
    assert published["fetched_at"] == NOW and published["stats"] == client.get("/api/hiring").get_json()["stats"]
    row = next(row for row in published["postings"] if row["id"] == "mma:1")
    assert not any(name in row for name in TEXT_FIELDS)
    assert (row["title"], row["skills"], row["role"]) == ("AI 연구원", ["Python"], "ai_data")
    assert row["firms"] == [{"name": "(주)가람 기업부설연구소", "category_id": "ai_ml"}]
    everything = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in out.rglob("*") if p.is_file())
    assert "모델 개발" not in everything

    summary = json.loads((out / "data" / "results-summary.json").read_text(encoding="utf-8"))
    assert summary["overview"]["updated"]["hiring"] == NOW and summary["overview"]["updated"]["snapshot"]
    firms = json.loads((out / "data" / "firms.json").read_text(encoding="utf-8"))["firms"]
    assert {firm["name"]: firm["postings"] for firm in firms}["(주)가람 기업부설연구소"] == 2

    # Opting in publishes the excerpts too.
    config["hiring"] = {"public_excerpts": True}
    static_site.export_site(out)
    published = json.loads((out / "data" / "hiring.json").read_text(encoding="utf-8"))
    assert next(row for row in published["postings"] if row["id"] == "mma:1")["duties"] == ["모델 개발"]
