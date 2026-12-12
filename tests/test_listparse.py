#!/usr/bin/env python3
"""Tests for reading any list of firms: formats, column detection, rows and the analysis."""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.core import listparse, pdf_parser_rule, roster  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
LIST_2026_CSV = REPO_ROOT / "data" / "2026_전문연구요원_인원배정.csv"
LIST_2026_PDF = REPO_ROOT / "data" / "2026_전문연구요원_인원배정.pdf"

LIST = pd.DataFrame({
    "연번": ["1", "2", "3", "4", "5", "6"],
    "업종구분": ["중소기업", "중소기업", "중견기업", "중견기업", "대학원연구기관", "과기원"],
    "업체명": [
        "㈜알파 기업부설연구소", "베타 주식회사 AI연구소", "감마(주) 서울연구소", "감마(주) 중앙연구소",
        "델타대학교대학원", "한국과학기술원",
    ],
    "소재지": [
        "서울특별시 강남구 테헤란로", "경기도 수원시 영통구 신원로", "서울 마포구 신촌로",
        "충청북도 청주시 흥덕구", "부산광역시 금정구", "대전광역시 유성구 대학로",
    ],
    "26년 배정인원": ["총괄배정", "총괄배정", "2", "3", "교육부 총괄배정", "400"],
    "관할청": ["서울", "경인", "서울", "충북", "부산.울산", "대전.충남"],
})


def write_csv(path: Path, frame: pd.DataFrame = LIST, **kwargs) -> Path:
    frame.to_csv(path, index=False, **kwargs)
    return path


# --- Addresses ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, sido, sigungu, rest",
    [
        ("서울특별시 강남구 테헤란로 152", "서울", "강남구", "테헤란로 152"),
        ("서울시 중구 퇴계로", "서울", "중구", "퇴계로"),
        ("서울 마포구 신촌로", "서울", "마포구", "신촌로"),
        ("경기도 수원시 영통구 신원로 306", "경기", "수원시 영통구", "신원로 306"),
        ("경기 김포시 양촌읍", "경기", "김포시", "양촌읍"),
        ("대구광역시 달성군 현풍읍 테크노중앙대로", "대구", "달성군", "현풍읍 테크노중앙대로"),
        ("강원특별자치도 춘천시 강원대학길", "강원", "춘천시", "강원대학길"),
        ("강원도 원주시", "강원", "원주시", ""),
        ("전북특별자치도 전주시 덕진구 백제대로", "전북", "전주시 덕진구", "백제대로"),
        ("전라북도 익산시", "전북", "익산시", ""),
        ("세종특별자치시 한누리대로", "세종", None, "한누리대로"),
        ("세종시 조치원읍", "세종", None, "조치원읍"),
        ("제주특별자치도 제주시 첨단로", "제주", "제주시", "첨단로"),
        ("충청남도 천안시 동남구 상명대길", "충남", "천안시 동남구", "상명대길"),
        ("경상북도 포항시 남구 청암로", "경북", "포항시 남구", "청암로"),
        ("(우)35208 대전광역시 서구 청사로 189", "대전", "서구", "청사로 189"),
        ("서울특별시강남구 테헤란로", "서울", "강남구", "테헤란로"),
        # 광주광역시 and 경기도 광주시 share a spelling.
        ("광주광역시 북구 첨단과기로", "광주", "북구", "첨단과기로"),
        ("광주시 북구 첨단과기로", "광주", "북구", "첨단과기로"),
        ("경기도 광주시 오포읍", "경기", "광주시", "오포읍"),
        ("충청북도", "충북", None, ""),
        ("서울특별시 강남구, 테헤란로 152", "서울", "강남구", "테헤란로 152"),
        # No 시·도, but the 시·군·구 is still readable.
        ("수원시 영통구 신원로", None, "수원시 영통구", "신원로"),
        ("Seoul, Korea", None, None, "Seoul, Korea"),
        ("", None, None, ""),
    ],
)
def test_parse_address(text, sido, sigungu, rest):
    assert listparse.parse_address(text) == listparse.Address(sido, sigungu, rest)


def test_every_sido_has_a_short_form_for_each_spelling():
    assert len(listparse.SIDO) == 17
    for short, spellings in listparse.SIDO_SPELLINGS.items():
        for spelling in (short, *spellings):
            assert listparse.parse_address(f"{spelling} 중구 가나로").sido == short


# --- Columns -----------------------------------------------------------------------

def test_columns_of_an_allocation_list_are_found_by_header():
    assert listparse.detect_columns(LIST) == {
        "name": "업체명", "address": "소재지", "kind": "업종구분",
        "seats": "26년 배정인원", "office": "관할청", "number": "연번",
    }


@pytest.mark.parametrize(
    "headers, expected",
    [
        (["No", "Company Name", "Address"], {"number": "No", "name": "Company Name", "address": "Address"}),
        (["회사명", "주소", "업종"], {"name": "회사명", "address": "주소", "kind": "업종"}),
        (["기관명", "Location", "지방청"], {"name": "기관명", "address": "Location", "office": "지방청"}),
        # A contact's name does not win over the company column.
        (["name", "company", "location"], {"name": "company", "address": "location"}),
        # An alias inside a longer header; 전화번호 is not a 번호, 이메일주소 is not a place.
        (["업체명(연구소)", "이메일주소", "사업장 소재지(도로명)", "전화번호"],
         {"name": "업체명(연구소)", "address": "사업장 소재지(도로명)", "number": None}),
        (["업체명", "현역배정인원", "보충역배정인원"], {"name": "업체명", "seats": "현역배정인원"}),
    ],
)
def test_columns_by_header_alias(headers, expected):
    frame = pd.DataFrame([["x"] * len(headers)], columns=headers)
    found = listparse.detect_columns(frame)
    for field, column in expected.items():
        assert found[field] == column, field


def test_columns_are_found_by_content_when_headers_say_nothing():
    frame = pd.DataFrame({
        "a": ["서울", "경인", "서울", "부산"],  # a 관할청: 시·도 names with nothing after them
        "b": ["서울특별시 강남구 테헤란로", "경기도 성남시 분당구", "서울 마포구", "부산광역시 금정구"],
        "c": ["(주)알파 연구소", "㈜베타", "감마 주식회사", "델타"],
        "d": ["1", "2", "3", "4"],
    })
    found = listparse.detect_columns(frame)
    assert (found["name"], found["address"]) == ("c", "b")
    assert found["office"] is None and found["number"] is None


def test_a_table_with_no_name_column_is_refused():
    frame = pd.DataFrame({"x": ["1", "2"], "y": ["서울특별시 강남구", "경기도 성남시"]})
    with pytest.raises(listparse.ListParseError, match="업체명"):
        listparse.detect_columns(frame)


# --- Reading files -----------------------------------------------------------------

def test_cp949_csv(tmp_path):
    frame = listparse.load_table(write_csv(tmp_path / "명단.csv", encoding="cp949"))
    assert list(frame.columns) == list(LIST.columns)
    assert frame["업체명"].tolist() == LIST["업체명"].tolist()


def test_utf8_csv_with_bom_and_a_title_line_above_the_header(tmp_path):
    path = tmp_path / "list.csv"
    path.write_text("2026년 인원배정 결과\n\n" + LIST.to_csv(index=False), encoding="utf-8-sig")
    frame = listparse.load_table(path)
    assert list(frame.columns) == list(LIST.columns) and len(frame) == 6


def test_tsv_whose_addresses_hold_commas(tmp_path):
    path = tmp_path / "list.tsv"
    path.write_text(
        "회사명\t주소\n(주)알파\t경기도 수원시 영통구 신원로 306, 1동 4층\n베타(주)\t서울특별시 중구 퇴계로 1, 2층\n",
        encoding="utf-8",
    )
    frame = listparse.load_table(path)
    assert frame["주소"].tolist()[0] == "경기도 수원시 영통구 신원로 306, 1동 4층"
    assert [record.sigungu for record in listparse.parse_firms(frame)] == ["수원시 영통구", "중구"]


def test_txt_with_one_name_on_each_line_keeps_the_first_line_and_commas(tmp_path):
    path = tmp_path / "names.txt"
    path.write_text("(주)알파 기업부설연구소\n(주)크래프톤(KRAFTON, Inc.) AI Research Center\n\n한국과학기술원\n",
                    encoding="utf-8")
    records = listparse.parse_firms(listparse.load_table(path))
    assert [record.company for record in records] == ["알파", "크래프톤", "한국과학기술원"]


def test_names_without_any_mark_are_all_firms_and_a_header_line_is_not(tmp_path):
    plain = tmp_path / "plain.txt"
    plain.write_text("가나전자\n다라화학\n", encoding="utf-8")
    assert listparse.load_table(plain)["업체명"].tolist() == ["가나전자", "다라화학"]

    headed = tmp_path / "headed.txt"
    headed.write_text("회사명\n가나전자\n다라화학\n", encoding="cp949")
    frame = listparse.load_table(headed)
    assert list(frame.columns) == ["회사명"] and frame["회사명"].tolist() == ["가나전자", "다라화학"]

    as_json = tmp_path / "names.json"
    as_json.write_text(json.dumps(["가나전자", "다라화학"], ensure_ascii=False), encoding="utf-8")
    assert [record.listed for record in listparse.parse_firms(listparse.load_table(as_json))] == ["가나전자", "다라화학"]


def test_a_data_cell_that_reads_like_a_column_name_is_not_a_header(tmp_path):
    path = tmp_path / "flags.csv"
    path.write_text("(주)알파 연구소,서울특별시 강남구,Yes\n베타(주),경기도 성남시 분당구,No\n", encoding="utf-8")
    frame = listparse.load_table(path)
    assert len(frame) == 2 and list(frame.columns) == ["col1", "col2", "col3"]

    path.write_text("베타(주),경기도 성남시 분당구,No\n(주)알파 연구소,서울특별시 강남구,Yes\n", encoding="utf-8")
    assert len(listparse.load_table(path)) == 2  # also when it is in the first row

    years = tmp_path / "years.csv"
    years.write_text("업체명,2025,2026\n(주)알파 연구소,1,2\n", encoding="utf-8")
    assert list(listparse.load_table(years).columns) == ["업체명", "2025", "2026"]


def test_csv_without_a_header_row(tmp_path):
    path = tmp_path / "raw.csv"
    path.write_text("1,(주)알파 연구소,서울특별시 강남구\n2,베타 주식회사,경기도 성남시 분당구\n", encoding="utf-8")
    frame = listparse.load_table(path)
    assert list(frame.columns) == ["col1", "col2", "col3"] and len(frame) == 2
    found = listparse.detect_columns(frame)
    assert (found["name"], found["address"]) == ("col2", "col3")


@pytest.mark.parametrize("wrap", [lambda rows: rows, lambda rows: {"firms": rows, "count": len(rows)}])
def test_json_list_of_objects(tmp_path, wrap):
    rows = [
        {"name": "(주)알파 연구소", "address": "서울특별시 강남구", "tags": ["ai"], "seats": 2},
        {"name": "베타", "address": None, "homepage": "https://example.com"},
    ]
    path = tmp_path / "firms.json"
    path.write_text(json.dumps(wrap(rows), ensure_ascii=False), encoding="utf-8")
    frame = listparse.load_table(path)
    assert list(frame.columns) == ["name", "address", "tags", "seats", "homepage"]
    assert frame.iloc[0].tolist() == ["(주)알파 연구소", "서울특별시 강남구", '["ai"]', "2", ""]
    assert frame.iloc[1]["address"] == ""


@pytest.mark.parametrize("body", ['{"rows": []}', "[1, 2]", "not json"])
def test_json_in_another_shape_is_refused(tmp_path, body):
    path = tmp_path / "x.json"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(listparse.ListParseError, match="JSON"):
        listparse.load_table(path)


def test_xlsx_without_openpyxl_says_how_to_install_it(tmp_path, monkeypatch):
    def missing(*args, **kwargs):
        raise ImportError("Missing optional dependency 'openpyxl'.")

    monkeypatch.setattr(pd, "read_excel", missing)
    path = tmp_path / "list.xlsx"
    path.write_bytes(b"PK")
    with pytest.raises(listparse.ListParseError, match="uv add openpyxl"):
        listparse.load_table(path)


def test_xlsx_sheet_with_a_title_row(tmp_path, monkeypatch):
    sheet = pd.DataFrame([
        ["지정업체 현황", None, None],
        ["연번", "업체명", "소재지"],
        ["1", "(주)알파 연구소", "서울특별시 강남구"],
        [None, None, None],
        ["2", "베타(주)", "인천광역시 연수구"],
    ])
    monkeypatch.setattr(pd, "read_excel", lambda path, header=None, dtype=None: sheet)
    path = tmp_path / "list.xlsx"
    path.write_bytes(b"PK")
    frame = listparse.load_table(path)
    assert list(frame.columns) == ["연번", "업체명", "소재지"]
    assert frame["업체명"].tolist() == ["(주)알파 연구소", "베타(주)"]


def test_unknown_type_missing_file_and_empty_file(tmp_path):
    (tmp_path / "list.docx").write_bytes(b"x")
    (tmp_path / "empty.csv").write_text("\n", encoding="utf-8")
    with pytest.raises(listparse.ListParseError, match="지원하지 않는"):
        listparse.load_table(tmp_path / "list.docx")
    with pytest.raises(listparse.ListParseError, match="찾을 수 없습니다"):
        listparse.load_table(tmp_path / "gone.csv")
    with pytest.raises(listparse.ListParseError, match="행을 찾지 못했습니다"):
        listparse.load_table(tmp_path / "empty.csv")


class FakePdf:
    """What pdfplumber.open returns, with the tables given page by page."""

    def __init__(self, pages):
        self.pages = [SimpleNamespace(extract_tables=lambda tables=tables: tables) for tables in pages]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


OTHER_PDF = FakePdf([
    [[["번호", "회사명", "주소"], ["1", "(주)알파\n연구소", "서울특별시 강남구"]]],
    [[["2", "베타(주)", "경기도 성남시 분당구"], [None, None, None]]],  # continues without a header
])


def test_pdf_that_is_not_an_allocation_list_falls_back_to_its_own_tables(tmp_path, monkeypatch):
    def no_table(*args, **kwargs):
        raise roster.RosterError("PDF에서 표를 찾지 못했습니다.")

    monkeypatch.setattr(roster, "extract_frame", no_table)
    monkeypatch.setattr(pdf_parser_rule, "pdfplumber", SimpleNamespace(open=lambda path: OTHER_PDF))
    path = tmp_path / "other.pdf"
    path.write_bytes(b"%PDF-1.4")
    frame = listparse.load_table(path)
    assert list(frame.columns) == ["번호", "회사명", "주소"]
    assert frame["회사명"].tolist() == ["(주)알파 연구소", "베타(주)"]


def test_pdf_rows_mislabelled_as_an_allocation_list_are_not_trusted(tmp_path, monkeypatch):
    # extract_frame labels cells by position when a header does not match its columns.
    mislabelled = pd.DataFrame([["1", "(주)알파", "02-000-0000", "x", "y", "z"]], columns=roster.CANONICAL_COLUMNS)
    monkeypatch.setattr(roster, "extract_frame", lambda *args, **kwargs: mislabelled)
    monkeypatch.setattr(pdf_parser_rule, "pdfplumber", SimpleNamespace(open=lambda path: OTHER_PDF))
    path = tmp_path / "other.pdf"
    path.write_bytes(b"%PDF-1.4")
    assert list(listparse.load_table(path).columns) == ["번호", "회사명", "주소"]


@pytest.mark.skipif(not LIST_2026_PDF.exists(), reason="2026 PDF not present")
def test_the_2026_pdf_reads_like_its_csv():
    from_pdf = listparse.parse_firms(listparse.load_table(LIST_2026_PDF))
    from_csv = listparse.parse_firms(listparse.load_table(LIST_2026_CSV))
    assert len(from_pdf) == 1005
    assert [record.firm_key for record in from_pdf] == [record.firm_key for record in from_csv]


# --- Rows --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("2", (2, False)),
        ("241명", (241, False)),
        ("1,234", (1234, False)),
        ("총괄배정", (None, True)),
        ("교육부 총괄배정", (None, True)),
        ("한국과기원 포함", (None, False)),
        ("미배정", (None, False)),
        ("", (None, False)),
    ],
)
def test_parse_seats(text, expected):
    assert listparse.parse_seats(text) == expected


def test_a_row_is_split_into_company_lab_legal_form_and_region():
    records = listparse.parse_firms(LIST)
    first = records[0]
    assert (first.listed, first.company, first.lab) == ("(주)알파 기업부설연구소", "알파", "기업부설연구소")
    assert (first.legal_form, first.academic) == ("주식회사", False)
    assert first.firm_key == roster.firm_key("(주)알파 기업부설연구소")
    assert first.company_key == "알파"
    assert (first.address, first.sido, first.sigungu) == ("서울특별시 강남구 테헤란로", "서울", "강남구")
    assert (first.kind, first.office, first.number) == ("중소기업", "서울", "1")
    assert (first.seats, first.pooled, first.seats_text) == (None, True, "총괄배정")

    assert [record.seats for record in records] == [None, None, 2, 3, None, 400]
    assert [record.pooled for record in records] == [True, True, False, False, True, False]
    university = records[4]
    assert university.academic and university.company == "델타대학교대학원" and university.lab == ""
    assert university.legal_form is None


def test_blank_names_and_a_repeated_header_are_not_rows():
    frame = pd.DataFrame({"업체명": ["(주)알파", "", "업체명", "  "], "소재지": ["서울 중구", "x", "소재지", "y"]})
    assert [record.listed for record in listparse.parse_firms(frame)] == ["(주)알파"]


def test_columns_can_be_given_instead_of_detected():
    frame = pd.DataFrame({"x": ["가나다"], "y": ["인천광역시 연수구"]})
    records = listparse.parse_firms(frame, {"name": "x", "address": "y"})
    assert (records[0].listed, records[0].sido) == ("가나다", "인천")
    with pytest.raises(listparse.ListParseError):
        listparse.parse_firms(frame, {"name": "missing"})


def test_records_frame_has_a_column_per_field_and_whole_number_seats(tmp_path):
    frame = listparse.records_frame(listparse.parse_firms(LIST))
    assert list(frame.columns)[:7] == ["listed", "company", "lab", "legal_form", "academic", "firm_key", "company_key"]
    out = tmp_path / "out.csv"
    frame.to_csv(out, index=False)
    back = pd.read_csv(out, dtype=str, keep_default_na=False)
    assert back["seats"].tolist() == ["", "", "2", "3", "", "400"]


# --- Analysis ----------------------------------------------------------------------

def test_analysis_counts():
    result = listparse.analyze(listparse.parse_firms(LIST))
    assert (result["rows"], result["companies"], result["academic"]) == (6, 5, 2)
    assert result["by_sido"] == {"서울": 2, "경기": 1, "대전": 1, "부산": 1, "충북": 1}
    assert list(result["by_kind"].items())[:2] == [("중견기업", 2), ("중소기업", 2)]
    assert result["by_office"]["서울"] == 2
    assert result["by_legal_form"] == {"주식회사": 4} and result["no_legal_form"] == 2
    assert result["seats"] == {"total": 405, "rows": 3, "pooled": 3}
    assert result["multi_lab"] == [{"company": "감마", "labs": ["서울연구소", "중앙연구소"]}]
    assert result["duplicates"] == [] and result["no_address"] == [] and result["no_sido"] == []


def test_analysis_points_at_rows_worth_a_second_look():
    frame = pd.DataFrame({
        "업체명": ["(주)알파 연구소", "㈜알파 연구소", "베타(주)", "감마(주)"],
        "소재지": ["서울특별시 중구", "서울특별시 종로구", "", "판교로 1"],
    })
    result = listparse.analyze(listparse.parse_firms(frame))
    assert [(item["name"], item["count"]) for item in result["duplicates"]] == [("(주)알파 연구소", 2)]
    assert result["duplicates"][0]["rows"][1]["address"] == "서울특별시 종로구"
    assert result["multi_lab"] == []  # the same lab twice is a duplicate, not two labs
    assert result["no_address"] == ["베타(주)"]
    assert result["no_sido"] == [{"name": "감마(주)", "address": "판교로 1"}]


def test_the_2026_list_parses_completely():
    records = listparse.parse_firms(listparse.load_table(LIST_2026_CSV))
    result = listparse.analyze(records)
    assert result["rows"] == len(records) == 1005
    assert result["by_kind"] == {"중소기업": 772, "대학원연구기관": 117, "중견기업": 111, "과기원": 5}
    assert all(record.sido in listparse.SIDO for record in records)
    assert sum(result["by_sido"].values()) == 1005 and result["by_sido"]["서울"] == 482
    assert result["no_address"] == [] and result["no_sido"] == []
    assert result["seats"]["pooled"] == 772 + 117
    assert all(record.company and record.firm_key for record in records)
    assert {"company": "대원제약", "labs": ["서울연구소", "중앙연구소", "기술연구소"]} in result["multi_lab"]


# --- CLI ---------------------------------------------------------------------------

def test_format_table_aligns_hangul_and_right_aligns_numbers():
    lines = listparse.format_table([["서울", 482], ["대전.충남", 90]], ["관할청", "rows"]).splitlines()
    assert lines == ["관할청     rows", "---------  ----", "서울        482", "대전.충남    90"]


def test_cli_columns(tmp_path, capsys):
    assert listparse.main(["columns", str(write_csv(tmp_path / "list.csv"))]) == 0
    out = capsys.readouterr().out
    assert "list.csv: 6 rows" in out
    assert any(line.split()[:2] == ["업체명", "name"] for line in out.splitlines())


def test_cli_parse_writes_csv_and_prints_json(tmp_path, capsys):
    source = write_csv(tmp_path / "list.csv")
    out_csv = tmp_path / "out" / "parsed.csv"
    assert listparse.main(["parse", str(source), "-o", str(out_csv)]) == 0
    assert "Wrote 6 rows" in capsys.readouterr().out
    written = pd.read_csv(out_csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert written["company"].tolist()[:2] == ["알파", "베타"] and written["sido"].tolist()[1] == "경기"

    assert listparse.main(["parse", str(source), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 6 and rows[2]["seats"] == 2 and rows[0]["pooled"] is True
    assert "알파" in json.dumps(rows, ensure_ascii=False)

    assert listparse.main(["parse", str(source)]) == 0
    assert "6 rows." in capsys.readouterr().out


def test_cli_analyze_a_file(tmp_path, capsys):
    source = write_csv(tmp_path / "list.csv")
    assert listparse.main(["analyze", str(source), "--json"]) == 0
    out = capsys.readouterr().out
    assert "서울" in out and "\\u" not in out  # ensure_ascii=False
    result = json.loads(out)
    assert result["source"] == "list.csv" and result["rows"] == 6

    assert listparse.main(["analyze", str(source)]) == 0
    text = capsys.readouterr().out
    assert "Companies with more than one lab: 1" in text and "감마" in text


def test_cli_analyze_defaults_to_the_active_list(tmp_path, monkeypatch, capsys):
    (tmp_path / "data").mkdir()
    write_csv(tmp_path / "data" / "2026_전문연구요원_인원배정.csv")
    monkeypatch.setattr(roster, "BASE_DIR", tmp_path)
    monkeypatch.setattr(roster, "load_config", lambda: {"data": {"roster": ""}})
    assert listparse.main(["analyze"]) == 0
    assert "List: 2026_전문연구요원_인원배정.csv" in capsys.readouterr().out

    (tmp_path / "data" / "2026_전문연구요원_인원배정.csv").unlink()
    assert listparse.main(["analyze"]) == 1
    assert "명단이 없습니다" in capsys.readouterr().err


def test_cli_reports_errors_and_returns_1(tmp_path, capsys):
    assert listparse.main(["parse", str(tmp_path / "gone.csv")]) == 1
    assert "Error:" in capsys.readouterr().err
