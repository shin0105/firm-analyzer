#!/usr/bin/env python3
"""Tests for the Flask API, through its test client.

Covers the export endpoint, firm search and detail, serving the built
frontend, and the input checks that keep URL segments and upload names from
reaching the filesystem unchecked. The 명단 endpoints are in test_roster.py.
"""

import json
import re
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.core import segmentation as seg  # noqa: E402
from firm_analyzer.core.results import summary_body  # noqa: E402
from firm_analyzer.web import app as web  # noqa: E402

CATEGORIES = [
    {"id": "ai_ml", "name": "AI/Machine Learning", "color": "#9C27B0"},
    {"id": "general", "name": "General", "color": "#607D8B"},
]


@pytest.fixture
def results(tmp_path):
    firm_dir = tmp_path / "results" / "ai_ml" / "알파"
    firm_dir.mkdir(parents=True)
    (firm_dir / "summary.md").write_text("# 알파\n\n**Address:** 서울\n\n본문\n", encoding="utf-8")
    (firm_dir / "segmentation.json").write_text(json.dumps({"sector": "ict_software"}))
    (tmp_path / "results" / "general" / "베타").mkdir(parents=True)
    return tmp_path / "results"


def make_client(monkeypatch, results, data_source="csv"):
    config = {
        "app": {"data_source": data_source},
        "categories": CATEGORIES,
        "output": {"directory": str(results)},
    }
    monkeypatch.setattr(web, "load_config", lambda: config)
    web.app.config["TESTING"] = True
    return web.app.test_client()


@pytest.fixture
def client(monkeypatch, results):
    return make_client(monkeypatch, results)


def test_results_summary_counts_folders(client):
    data = client.get("/api/results/summary").get_json()
    assert data["ai_ml"]["count"] == 1
    assert data["general"]["count"] == 1
    assert data["total"] == 2


def test_results_include_segmentation_and_no_paths(client):
    firms = client.get("/api/results/ai_ml").get_json()["firms"]
    assert firms == [
        {"name": "알파", "summary": "# 알파\n\n**Address:** 서울\n\n본문\n",
         "segmentation": {"sector": "ict_software"}}
    ]


@pytest.mark.parametrize("category", ["nope", "..", "%2E%2E"])
def test_unknown_category_is_rejected(client, category):
    assert client.get(f"/api/results/{category}").status_code == 404


def test_export_csv_downloads_every_firm(client):
    response = client.get("/api/export.csv")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert "attachment" in response.headers["Content-Disposition"]
    text = response.data.decode("utf-8-sig")
    lines = text.strip().splitlines()
    # Every row is labelled as AI-generated, so the label survives copying rows out.
    assert lines[0].startswith("notice,firm_name,address,category_id")
    assert len(lines) == 3
    assert all(line.startswith("AI 생성·미검증 참고자료") for line in lines[1:])
    assert ",알파,서울,ai_ml" in lines[1]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("보고서.pdf", "보고서.pdf"),
        ("2027_명단.CSV", "2027_명단.CSV"),
        ("../../../etc/x.pdf", "x.pdf"),
        ("..\\..\\x.pdf", "x.pdf"),
        (".hidden.pdf", None),
        ("notes.txt", None),
        ("..", None),
        ("", None),
    ],
)
def test_safe_upload_name(raw, expected):
    assert web.safe_upload_name(raw) == expected


# ---------------------------------------------------------------------------
# /api/firms search and /api/firms/<category>/<firm> detail
# ---------------------------------------------------------------------------

ALPHA = {
    "job_industry": {"group": "it_web_telecom", "sub": "it_solution_si"},
    "sector": "ict_software",
    "subsector": "data_ai_solution",
    "verticals": ["ai_ml", "genai_llm"],
    "business_model": "b2b_saas",
    "confidence": {"sector": "high"},
    "evidence": {"sector": "문서 검색 SaaS를 판매"},
    "signals": ["LLM", "SaaS"],
}
BETA = {
    "job_industry": {"group": "manufacturing_chem", "sub": "mfg_semi_optics_lcd"},
    "sector": "semiconductor_hardware",
    "subsector": "fabless_design",
    "verticals": ["chip_design"],
    "business_model": "hardware_product",
    "confidence": {"sector": "low"},
}


def write_firm(root, category, name, body, segmentation=None, address="서울"):
    firm_dir = root / category / name
    firm_dir.mkdir(parents=True)
    text = f"# {name}\n\n**Address:** {address}\n**Category:** {category}\n\n"
    if segmentation is not None:
        taxonomy = seg.load_taxonomy()
        record = seg.validate_segmentation(segmentation, taxonomy)
        (firm_dir / "segmentation.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        text += seg.segmentation_markdown(record, taxonomy) + "\n\n"
    (firm_dir / "summary.md").write_text(text + body, encoding="utf-8")
    return firm_dir


@pytest.fixture
def catalog(tmp_path):
    root = tmp_path / "results"
    write_firm(root, "ai_ml", "알파", "### 알파\n\n- **사업 분야**: LLM 기반 문서 검색 솔루션을 판매합니다.\n", ALPHA)
    write_firm(root, "ai_ml", "감마", "### 감마\n\n- 차량용 반도체 테스트 장비를 유통합니다.\n", address="부산")
    write_firm(root, "general", "베타반도체", "### 베타반도체\n\n팹리스 설계 회사입니다.\n", BETA)
    write_firm(root, "general", "델타", "### 델타\n\n물류 로봇을 만듭니다.\n")
    # A folder for a category the config does not declare is never listed.
    write_firm(root, "secret", "숨김", "### 숨김\n\n반도체\n")
    # Things the detail endpoint must refuse to treat as firms.
    (root / "general" / "notes.txt").write_text("not a firm", encoding="utf-8")
    outside = write_firm(tmp_path / "elsewhere", "x", "외부", "### 외부\n\n유출되면 안 됨\n")
    (root / "general" / "탈출").symlink_to(outside, target_is_directory=True)
    return root


@pytest.fixture
def firms_client(monkeypatch, catalog):
    return make_client(monkeypatch, catalog)


def names(response):
    assert response.status_code == 200, response.get_json()
    return [firm["name"] for firm in response.get_json()["firms"]]


def test_firms_lists_every_configured_category_without_summaries(firms_client):
    data = firms_client.get("/api/firms").get_json()
    # By name across categories. Neither the unconfigured category nor the
    # symlink that points outside the results tree is listed.
    assert [f["name"] for f in data["firms"]] == ["감마", "델타", "베타반도체", "알파"]
    assert data["count"] == data["total"] == 4
    assert all("summary" not in firm for firm in data["firms"])


def test_firm_row_shape(firms_client):
    firms = {f["name"]: f for f in firms_client.get("/api/firms").get_json()["firms"]}
    alpha = firms["알파"]
    assert {k: v for k, v in alpha.items() if k != "snippet"} == {
        "name": "알파",
        "employees": None,
        "revenue_eok": None,
        "revenue_year": None,
        "alerts": [],
        "category_id": "ai_ml",
        "category": "AI/Machine Learning",
        "address": "서울",
        "roster": {"status": "unlisted", "year": None, "kind": None, "seats": None, "successor": None},
        "segmented": True,
        "field_group": "ai_ml",
        "field_sub": "data_platform",
        "sector": "ict_software",
        "subsector": "data_ai_solution",
        "verticals": ["ai_ml", "genai_llm"],
        "business_model": "b2b_saas",
        "sector_confidence": "high",
        "job_industry_group": "it_web_telecom",
        "job_industry_sub": "it_solution_si",
        "postings": 0,
        "researched_at": None,
        "research_method": None,
        "relabelled_at": None,
    }
    # The snippet is the prose: no header, no 세분류 table, no Markdown.
    assert alpha["snippet"] == "사업 분야: LLM 기반 문서 검색 솔루션을 판매합니다."
    assert firms["감마"]["segmented"] is False
    assert firms["감마"]["sector"] is None and firms["감마"]["verticals"] == []


@pytest.mark.parametrize(
    "query, expected",
    [
        ("q=llm", ["알파"]),            # summary text, case-insensitive
        ("q=델타", ["델타"]),            # firm name
        ("q=부산", ["감마"]),            # header lines are summary text too
        ("q=%20%20", ["감마", "델타", "베타반도체", "알파"]),  # blank = no search
        ("q=없는말", []),
    ],
)
def test_search_matches_name_and_summary(firms_client, query, expected):
    assert names(firms_client.get(f"/api/firms?{query}")) == expected


def test_search_puts_name_matches_first(firms_client):
    # 베타반도체 matches by name; 감마 only mentions 반도체 in its summary.
    assert names(firms_client.get("/api/firms?q=반도체")) == ["베타반도체", "감마"]


def test_search_snippet_centres_on_the_match(monkeypatch, tmp_path):
    body = "가" * 300 + " 희귀단어 " + "나" * 300
    write_firm(tmp_path / "results", "general", "긴회사", body)
    client = make_client(monkeypatch, tmp_path / "results")
    firm = client.get("/api/firms?q=희귀단어").get_json()["firms"][0]
    assert "희귀단어" in firm["snippet"]
    assert firm["snippet"].startswith("…") and firm["snippet"].endswith("…")
    assert len(firm["snippet"]) <= 92


@pytest.mark.parametrize(
    "query, expected",
    [
        ("category=general", ["델타", "베타반도체"]),
        ("sector=ict_software", ["알파"]),
        ("vertical=chip_design", ["베타반도체"]),
        ("vertical=ai_ml", ["알파"]),
        ("business_model=b2b_saas", ["알파"]),
        ("confidence=low", ["베타반도체"]),
        ("segmented=true", ["베타반도체", "알파"]),
        ("segmented=false", ["감마", "델타"]),
        ("category=ai_ml&segmented=false", ["감마"]),
        ("q=반도체&sector=semiconductor_hardware", ["베타반도체"]),
        ("category=ai_ml&sector=semiconductor_hardware", []),
        # 사람인 업종: a 대분류 or a 중분류 id.
        ("job_industry=it_web_telecom", ["알파"]),
        ("job_industry=it_solution_si", ["알파"]),
        ("job_industry=mfg_semi_optics_lcd", ["베타반도체"]),
        ("job_industry=med_pharma_bio", []),
        ("job_industry=manufacturing_chem&category=ai_ml", []),
        # The viewer's axis: an area or one of its sub-fields.
        ("field=ai_ml", ["알파"]),
        ("field=data_platform", ["알파"]),
        ("field=semi_electronics", ["베타반도체"]),
        ("field=medical_ai", []),
    ],
)
def test_firm_filters(firms_client, query, expected):
    assert names(firms_client.get(f"/api/firms?{query}")) == expected


def test_total_counts_the_scanned_category(firms_client):
    data = firms_client.get("/api/firms?category=ai_ml&segmented=true").get_json()
    assert (data["count"], data["total"]) == (1, 2)


@pytest.mark.parametrize(
    "query, message",
    [
        ("category=nope", "Unknown category: nope"),
        ("category=..", "Unknown category: .."),
        ("category=secret", "Unknown category: secret"),
        ("sector=nope", "Unknown sector: nope"),
        ("sector=data_ai_solution", "Unknown sector: data_ai_solution"),  # a subsector id
        ("vertical=nope", "Unknown vertical: nope"),
        ("business_model=nope", "Unknown business_model: nope"),
        ("confidence=certain", "Unknown confidence: certain"),
        ("job_industry=nope", "Unknown job_industry: nope"),
        ("job_industry=ict_software", "Unknown job_industry: ict_software"),  # a sector id
        ("segmented=maybe", "segmented must be true or false, not maybe"),
        ("field=nope", "Unknown field: nope"),
        ("field=ict_software", "Unknown field: ict_software"),  # a sector id
        ("roster=2025", "roster must be one of current, dropped, all, not 2025"),
    ],
)
def test_firm_filters_reject_unknown_ids(firms_client, query, message):
    response = firms_client.get(f"/api/firms?{query}")
    assert response.status_code == 400
    assert response.get_json()["error"] == message


def test_firm_detail_returns_summary_and_segmentation(firms_client):
    response = firms_client.get("/api/firms/ai_ml/알파")
    assert response.status_code == 200
    data = response.get_json()
    assert data["name"] == "알파"
    assert (data["category_id"], data["category"], data["address"]) == ("ai_ml", "AI/Machine Learning", "서울")
    assert data["summary"].startswith("# 알파\n")
    assert "## 세분류 (Segmentation)" in data["summary"]
    assert data["segmentation"]["sector"] == "ict_software"


@pytest.fixture
def roster_client(monkeypatch, tmp_path):
    """Results of two years: 알파 is on both lists, 베타 left, 감마 left under a new name."""
    from firm_analyzer.core import roster

    data = tmp_path / "home" / "data"
    data.mkdir(parents=True)
    (data / "2025_전문연구요원_인원배정.csv").write_text(
        "업체명,소재지\n(주)알파,서울\n베타(주),서울\n감마 연구소,부산\n", encoding="utf-8")
    (data / "2026_전문연구요원_인원배정.csv").write_text(
        "업종구분,업체명,소재지,26년 배정인원\n중소기업,㈜ 알파,서울,3\n중견기업,뉴감마,부산,총괄배정\n", encoding="utf-8")
    (data / "roster_successors.csv").write_text(
        "이전_이름,현재_이름,관계,근거\n감마 연구소,뉴감마,사명 변경,x\n베타(주),없어진 이름,사명 변경,x\n", encoding="utf-8")
    monkeypatch.setattr(roster, "BASE_DIR", tmp_path / "home")

    root = tmp_path / "results"
    write_firm(root, "general", "㈜ 알파", "예전 요약. 로봇.\n")
    write_firm(root, "ai_ml", "(주)알파", "새로 조사한 요약. 로봇.\n", ALPHA)  # the same firm, with labels
    write_firm(root, "general", "베타(주)", "로봇.\n")
    write_firm(root, "general", "감마 연구소", "로봇.\n")
    write_firm(root, "general", "뉴감마", "로봇.\n")
    write_firm(root, "general", "명단에 없던 곳", "로봇.\n")
    return make_client(monkeypatch, root)


def test_firms_that_left_the_active_list_are_hidden_by_default(roster_client):
    data = roster_client.get("/api/firms").get_json()
    # One 알파, and the labelled folder wins over the one spelled as on the list.
    assert [(f["name"], f["category_id"]) for f in data["firms"]] == [
        ("(주)알파", "ai_ml"), ("뉴감마", "general"), ("명단에 없던 곳", "general"),
    ]
    assert (data["count"], data["total"], data["dropped_matches"]) == (3, 3, 2)
    alpha = data["firms"][0]["roster"]
    assert alpha == {"status": "listed", "year": 2026, "kind": "중소기업", "seats": "3", "successor": None}


def test_dropped_firms_are_marked_and_point_to_their_successor(roster_client):
    data = roster_client.get("/api/firms?roster=dropped").get_json()
    rows = {f["name"]: f["roster"] for f in data["firms"]}
    assert set(rows) == {"감마 연구소", "베타(주)"}
    assert all((r["status"], r["year"]) == ("dropped", 2025) for r in rows.values())
    assert rows["감마 연구소"]["successor"] == {
        "name": "뉴감마", "relation": "사명 변경", "category_id": "general", "firm": "뉴감마",
    }
    assert rows["베타(주)"]["successor"] is None  # its new name is not on the active list
    assert (data["count"], data["total"], data["dropped_matches"]) == (2, 2, 0)
    assert len(names(roster_client.get("/api/firms?roster=all"))) == 5

    detail = roster_client.get("/api/firms/general/감마 연구소").get_json()
    assert detail["roster"] == rows["감마 연구소"]


def test_search_says_when_only_dropped_firms_match(roster_client):
    data = roster_client.get("/api/firms?q=베타").get_json()
    assert (data["count"], data["dropped_matches"]) == (0, 1)


def test_summary_and_csv_cover_the_active_list_only(roster_client):
    data = roster_client.get("/api/results/summary").get_json()
    assert (data["ai_ml"]["count"], data["general"]["count"], data["total"]) == (1, 2, 3)
    assert data["overview"] == {
        "segmented": 1,
        "fields": {"data_platform": 1},
        "job_industry": [{"group": "it_web_telecom", "sub": "it_solution_si", "count": 1}],
        "roster": {"name": "2026_전문연구요원_인원배정.csv", "year": 2026, "rows": 2, "dropped": 2},
        # No summary here carries a research date and nothing was crawled.
        "updated": {"profiles": None, "hiring": None, "snapshot": None},
    }
    text = roster_client.get("/api/export.csv").data.decode("utf-8-sig")
    assert len(text.strip().splitlines()) == 4
    assert "베타(주)" not in text and "감마 연구소" not in text


def test_static_site_keeps_dropped_firms_out_of_its_counts(roster_client, tmp_path):
    from firm_analyzer.web import static_site

    result = static_site.export_site(tmp_path / "site")
    assert (result["firms"], result["dropped"]) == (5, 2)
    summary = json.loads((tmp_path / "site" / "data" / "results-summary.json").read_text(encoding="utf-8"))
    # The snapshot is the API's answer plus the time it was written.
    assert summary["overview"]["updated"].pop("snapshot").startswith("20")
    live = roster_client.get("/api/results/summary").get_json()
    assert live["overview"]["updated"].pop("snapshot") is None
    assert summary == live


def test_firm_detail_without_segmentation(firms_client):
    data = firms_client.get("/api/firms/general/델타").get_json()
    assert data["segmentation"] is None
    assert "물류 로봇" in data["summary"]
    assert data["researched_at"] is None and data["research_method"] is None


def test_research_provenance_comes_from_summary_headers(monkeypatch, tmp_path):
    firm_dir = write_firm(tmp_path / "results", "ai_ml", "조사됨", "### 조사됨\n\n본문\n", ALPHA)
    summary = firm_dir / "summary.md"
    summary.write_text(
        summary.read_text(encoding="utf-8").replace(
            "**Category:** ai_ml\n",
            "**Category:** ai_ml\n**Researched:** 2026-11-14 23:55 KST\n"
            "**Method:** deep-research-v1 (Claude Code, in-session), taxonomy v3\n"
            "**Relabelled:** 2026-11-15 19:40 KST (taxonomy v3)\n",
        ),
        encoding="utf-8",
    )
    client = make_client(monkeypatch, tmp_path / "results")
    row = client.get("/api/firms").get_json()["firms"][0]
    detail = client.get("/api/firms/ai_ml/조사됨").get_json()
    for record in (row, detail):
        assert record["researched_at"] == "2026-11-14 23:55 KST"
        assert record["research_method"] == "deep-research-v1 (Claude Code, in-session), taxonomy v3"
        assert record["relabelled_at"] == "2026-11-15 19:40 KST (taxonomy v3)"
    assert detail["segmentation"]["job_industry"] == {"group": "it_web_telecom", "sub": "it_solution_si"}


@pytest.mark.parametrize(
    "path",
    [
        "/api/firms/nope/알파",
        "/api/firms/secret/숨김",           # folder exists, category not configured
        "/api/firms/../알파",
        "/api/firms/ai_ml/없는회사",
        "/api/firms/ai_ml/베타반도체",       # lives in another category
        "/api/firms/general/..",
        "/api/firms/general/.",
        "/api/firms/general/%2E%2E",
        "/api/firms/general/..%2Fsecret%2F숨김",
        "/api/firms/general/..%5Csecret%5C숨김",
        "/api/firms/general/notes.txt",     # a file, not a firm folder
        "/api/firms/general/탈출",           # symlink pointing outside results
    ],
)
def test_firm_detail_refuses_anything_but_a_firm_folder(firms_client, path):
    assert firms_client.get(path).status_code == 404


class ExplodingSupabase:
    def __getattr__(self, name):
        raise AssertionError("the firm endpoints must not query Supabase")


def test_firm_endpoints_read_local_folders_under_supabase(monkeypatch, catalog):
    client = make_client(monkeypatch, catalog, data_source="supabase")
    monkeypatch.setattr(web, "supabase_client", ExplodingSupabase())
    assert names(client.get("/api/firms?sector=ict_software")) == ["알파"]
    assert client.get("/api/firms/ai_ml/알파").status_code == 200


def test_summary_body_drops_a_hand_edited_segmentation_block():
    text = (
        "# 회사\n\n**Address:** 서울\n\n"
        "## 세분류 (Segmentation)\n\n| 축 | 값 |\n| --- | --- |\n| 산업 섹터 | 손으로 고침 |\n\n"
        "- sector: 근거\n\n### 회사\n\n본문입니다.\n"
    )
    assert summary_body(text) == "### 회사\n\n본문입니다."


# ---------------------------------------------------------------------------
# firm-export-site: the static snapshot the Vercel build serves
# ---------------------------------------------------------------------------

def every_output_text(root):
    return "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in root.rglob("*") if p.is_file())


def test_static_site_snapshot_mirrors_the_api(monkeypatch, catalog, tmp_path):
    from firm_analyzer.notice import NOTICE_MARKER
    from firm_analyzer.web import static_site

    client = make_client(monkeypatch, catalog)
    monkeypatch.setenv("KAKAO_JS_API_KEY", "kakao-test-key")
    out = tmp_path / "site"
    result = static_site.export_site(out)
    data = out / "data"

    rows = json.loads((data / "firms.json").read_text(encoding="utf-8"))["firms"]
    assert [row["name"] for row in rows] == names(client.get("/api/firms"))
    assert result["firms"] == 4 and not result["kakao_key_missing"]
    alpha = next(row for row in rows if row["name"] == "알파")
    assert "snippet" not in alpha
    assert alpha["sector"] == "ict_software"
    # The prose search runs on: no header, no segmentation table.
    assert "LLM 기반 문서 검색" in alpha["text"] and "**Address:**" not in alpha["text"]

    detail = json.loads((data / "firms" / f"{alpha['id']}.json").read_text(encoding="utf-8"))
    assert detail["segmentation"]["sector"] == "ict_software"
    assert NOTICE_MARKER in detail["summary"]
    assert len(list((data / "firms").iterdir())) == 4

    summary = json.loads((data / "results-summary.json").read_text(encoding="utf-8"))
    assert (summary["ai_ml"]["count"], summary["general"]["count"], summary["total"]) == (2, 2, 4)
    assert json.loads((data / "taxonomy.json").read_text(encoding="utf-8"))["sectors"]
    assert "알파" in (data / "firms_export.csv").read_bytes().decode("utf-8-sig")

    map_html = (out / "map" / "index.html").read_text(encoding="utf-8")
    assert "kakao-test-key" in map_html and "/static/js/firms_viewer.js" in map_html
    assert (out / "static" / "js" / "firms_viewer.js").is_file()


DEEP_SUMMARY = """# 엡실론

**Address:** 서울특별시 강남구
**Category:** AI/Software
**Researched:** 2026-11-17 00:24 KST
**Method:** deep-research-v2 (Claude Code, in-session), taxonomy v7
**Official Webpage:** [https://epsilon.example/ko](https://epsilon.example/ko)

## 한줄 요약

- 영상 AI를 만드는 회사다. 예전 요약의 로봇 사업은 확인되지 않았다.

## 사업 분야

- 분류 판단: 규칙에 따라 data_ai_solution 으로 두었다.
  - 이 하위 항목도 분류 설명이다.
- 매출: 2025년 58억원(사람인 카드 기준). 주요 고객은 확인하지 못했다.
- 주소: 사람인 카드와 홈페이지가 같다(아래 '확인하지 못한 것' 참고).
- 제품 페이지(https://epsilon.example/product, 2026-11 기준): 제품 3종.
- 회사 소개: https://about.epsilon.example/ (스크립트로만 렌더링되어 읽지 못함).

## 채용·전문연구요원

- 열린 공고 3건: https://epsilon.example/careers

## 확인하지 못한 것

- 임직원 수.

## 출처 (Sources)

- [epsilon.example/ko](https://epsilon.example/ko)
- [www.hankyung.com/article/1](https://www.hankyung.com/article/1)
- [www.hankyung.com/article/2](https://www.hankyung.com/article/2)
- [blog.unknown.example/a_(b)](https://blog.unknown.example/a_(b))
"""


def test_public_edition_is_short_and_shows_no_bookkeeping():
    from firm_analyzer.web.public_edition import public_summary

    text = public_summary(DEEP_SUMMARY)
    shown = re.sub(r"\]\([^)\s]+\)", "]", text.split("## 한줄 요약", 1)[1])
    for hidden in ("http", "session", "taxonomy", "규칙", "분류", "예전 요약", "스크립트", "카드", "확인하지 못한 것", "임직원", "공고"):
        assert hidden not in shown
    assert "Method" not in text and "Researched" not in text
    assert "- 영상 AI를 만드는 회사다." in text
    # Facts and the caveats on them stay.
    assert "2025년 58억원(사람인 기준). 주요 고객은 확인하지 못했다." in text
    assert "- 주소: 사람인과 홈페이지가 같다." in text
    # Addresses are links on words, and every source is still reachable.
    assert "[제품 페이지](https://epsilon.example/product)(2026-11 기준): 제품 3종." in text
    assert "[회사 소개](https://about.epsilon.example/)" in text
    assert text.rstrip().endswith(
        "[회사 홈페이지](https://epsilon.example/ko) · [한국경제](https://www.hankyung.com/article/1) · "
        "[한국경제 2](https://www.hankyung.com/article/2) · "
        "[blog.unknown.example](https://blog.unknown.example/a_%28b%29)"
    )


def test_public_edition_leaves_other_summaries_alone():
    from firm_analyzer.web.public_edition import public_summary

    plain = "# 알파\n\n**Address:** 서울\n\n- 예전 요약, https://a.example\n"
    assert public_summary(plain) == plain


PIPELINE_SUMMARY = """# 제타

**Address:** 서울

### 제타 요약

1. **사업 분야**
   - AI 채용 플랫폼과 인사 시스템을 만든다.
   - 병역특례 지정 업체다. 본사는 서울에 있다.

2. **채용 정보**
   - 백엔드 개발자를 찾는다.
   - 근무지는 서울이다.

3. **기술**
   - 추천 모델

### 채용 및 복지
- 연봉 협의

### 연혁
- 2020년 설립
"""


def test_public_edition_drops_hiring_from_pipeline_summaries():
    from firm_analyzer.web.public_edition import public_summary

    text = public_summary(PIPELINE_SUMMARY)
    for hidden in ("채용 정보", "백엔드", "근무지", "복지", "연봉", "병역특례"):
        assert hidden not in text
    # A firm that sells recruiting software keeps its business.
    for kept in ("AI 채용 플랫폼과 인사 시스템을 만든다.", "본사는 서울에 있다.", "추천 모델", "2020년 설립"):
        assert kept in text


FACTS = {
    "employees": {"count": 162, "as_of": "2026-09"},
    "revenue": {"eok": 131.0, "year": 2025},
    "alerts": [{"kind": "trading_halt", "date": "2025-08", "text": "거래정지", "url": "https://news.example/1"}],
}


def test_facts_reach_the_list_the_detail_and_the_csv(monkeypatch, catalog, tmp_path):
    from firm_analyzer.web import static_site

    client = make_client(monkeypatch, catalog)
    (catalog / "ai_ml" / "알파" / "facts.json").write_text(json.dumps(FACTS), encoding="utf-8")
    rows = {row["name"]: row for row in client.get("/api/firms").get_json()["firms"]}
    alpha = rows.pop("알파")
    assert (alpha["employees"], alpha["revenue_eok"], alpha["revenue_year"], alpha["alerts"]) == (
        162, 131.0, 2025, ["trading_halt"])
    for row in rows.values():
        assert (row["employees"], row["revenue_eok"], row["revenue_year"], row["alerts"]) == (None, None, None, [])
    assert client.get("/api/firms/ai_ml/알파").get_json()["facts"] == FACTS

    csv = client.get("/api/export.csv").data.decode("utf-8-sig").splitlines()
    header = csv[0].split(",")
    assert header.index("employees_as_of") == header.index("employees") + 1
    assert any("162,2026-09,131.0,2025,trading_halt" in line for line in csv)

    static_site.export_site(tmp_path / "site")
    published = json.loads((tmp_path / "site" / "data" / "firms.json").read_text(encoding="utf-8"))["firms"]
    assert next(row for row in published if row["name"] == "알파")["employees"] == 162


@pytest.mark.parametrize("change", [
    {"employees": {"count": "51~300", "as_of": "2026-09"}},
    {"employees": {"count": 10}},
    {"employees": {"count": 10, "as_of": "작년"}},
    {"revenue": {"eok": -1, "year": 2025}},
    {"alerts": [{"kind": "rumour", "date": "2026-01", "text": "x", "url": "https://a.example"}]},
    {"alerts": [{"kind": "bankruptcy", "date": "2026-01", "text": "x", "url": ""}]},
    {"hiring": True},
])
def test_unusable_facts_are_not_shown(change):
    from firm_analyzer.core.facts import facts_problems, usable_facts

    assert facts_problems(FACTS) == []
    assert facts_problems({}) == []
    assert facts_problems({**FACTS, **change})
    assert usable_facts({**FACTS, **change}) is None


def test_static_site_publishes_the_short_edition(monkeypatch, catalog, tmp_path):
    from firm_analyzer.web import static_site

    make_client(monkeypatch, catalog)
    folder = catalog / "ai_ml" / "엡실론"
    folder.mkdir()
    (folder / "summary.md").write_text(DEEP_SUMMARY, encoding="utf-8")
    alpha = json.loads((catalog / "ai_ml" / "알파" / "segmentation.json").read_text(encoding="utf-8"))
    alpha["evidence"] = {"sector": "INTERNAL-EVIDENCE (https://evidence.example)"}
    (folder / "segmentation.json").write_text(json.dumps(alpha, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "site"
    static_site.export_site(out)

    rows = json.loads((out / "data" / "firms.json").read_text(encoding="utf-8"))["firms"]
    row = next(r for r in rows if r["name"] == "엡실론")
    assert (row["researched_at"], row["research_method"], row["sector"]) == ("2026-11-17", None, "ict_software")
    published = every_output_text(out / "data")
    for hidden in ("INTERNAL-EVIDENCE", "in-session", "deep-research", "research_method,"):
        assert hidden not in published
    detail = json.loads((out / "data" / "firms" / f"{row['id']}.json").read_text(encoding="utf-8"))
    assert "AI 생성 콘텐츠" in detail["summary"]
    assert detail["segmentation"]["confidence"] == alpha["confidence"]


def test_static_site_publishes_nothing_the_api_hides(monkeypatch, catalog, tmp_path):
    from firm_analyzer.web import static_site

    make_client(monkeypatch, catalog)
    (catalog / "ai_ml" / "알파" / "raw_search.json").write_text(
        json.dumps({"results": [{"content": "SCRAPED-PAGE-TEXT"}]}), encoding="utf-8"
    )
    out = tmp_path / "site"
    static_site.export_site(out)

    published = every_output_text(out)
    assert "SCRAPED-PAGE-TEXT" not in published   # raw_search.json
    assert "유출되면 안 됨" not in published        # a symlink out of the results folder
    assert "숨김" not in published                 # a category the config does not declare


def test_static_site_rerun_drops_removed_firms(monkeypatch, catalog, tmp_path):
    import shutil

    from firm_analyzer.web import static_site

    make_client(monkeypatch, catalog)
    out = tmp_path / "site"
    static_site.export_site(out)
    shutil.rmtree(catalog / "general" / "델타")
    static_site.export_site(out)

    assert len(list((out / "data" / "firms").iterdir())) == 3
    assert "델타" not in every_output_text(out / "data")


def test_static_site_refuses_an_empty_snapshot(monkeypatch, tmp_path):
    from firm_analyzer.web import static_site

    make_client(monkeypatch, tmp_path / "no-results")
    out = tmp_path / "site"
    (out / "data").mkdir(parents=True)
    (out / "data" / "firms.json").write_text("{}", encoding="utf-8")

    with pytest.raises(static_site.ExportError):
        static_site.export_site(out)
    # A failed run leaves the previous snapshot in place.
    assert (out / "data" / "firms.json").is_file()
