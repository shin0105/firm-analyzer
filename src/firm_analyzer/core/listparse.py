#!/usr/bin/env python3
"""Any list of firms, read, taken apart and summarised.

`core/roster.py` imports the yearly 인원배정 list in the one shape the pipeline
reads. This module reads a list in whatever shape it arrives (CSV, TSV, XLSX,
PDF, JSON), finds which column holds the name and which the address, and
splits every row into fields:

    frame = load_table(Path("list.xlsx"))
    records = parse_firms(frame)          # FirmRecord per row
    analyze(records)                      # counts by 시·도, 업종구분, 관할청 …

A row's name goes through `names.split_firm_name` (company, lab, legal form)
and its address through `parse_address` (시·도 in the short form, 시·군·구).
Nothing here writes to data/ or changes the active list.

CLI (also `firm-list`):

    firm-list columns list.xlsx            # which column was read as what
    firm-list parse list.csv -o parsed.csv
    firm-list parse list.json --json
    firm-list analyze                      # the active 인원배정 list
    firm-list analyze data/2025_전문연구요원_인원배정.csv --json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

import pandas as pd

from firm_analyzer.config import BASE_DIR
from firm_analyzer.core import names, roster


class ListParseError(ValueError):
    """A list that cannot be read or has no name column. Safe to show users."""


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------

#: Short form of each 시·도 and the other spellings it is written with.
SIDO_SPELLINGS = {
    "서울": ("서울특별시", "서울시"),
    "부산": ("부산광역시", "부산시"),
    "대구": ("대구광역시", "대구시"),
    "인천": ("인천광역시", "인천시"),
    "광주": ("광주광역시",),  # "광주시" alone is also a city in 경기: see parse_address
    "대전": ("대전광역시", "대전시"),
    "울산": ("울산광역시", "울산시"),
    "세종": ("세종특별자치시", "세종시"),
    "경기": ("경기도",),
    "강원": ("강원특별자치도", "강원도"),
    "충북": ("충청북도",),
    "충남": ("충청남도",),
    "전북": ("전북특별자치도", "전라북도"),
    "전남": ("전라남도",),
    "경북": ("경상북도",),
    "경남": ("경상남도",),
    "제주": ("제주특별자치도", "제주도"),
}
SIDO = tuple(SIDO_SPELLINGS)
_SIDO_BY_SPELLING = {
    spelling: short for short, spellings in SIDO_SPELLINGS.items() for spelling in (short, *spellings)
}
#: Official names, longest first, for an address written without a space after them.
_SIDO_PREFIXES = sorted(
    (spelling for spelling in _SIDO_BY_SPELLING if len(spelling) > 3 or spelling == "경기도"),
    key=len, reverse=True,
)
#: 광주광역시's five 구. "광주시 북구" is 광주광역시; "광주시 오포읍" is 경기도 광주시.
_GWANGJU_GU = {"동구", "서구", "남구", "북구", "광산구"}
#: A postal code or country in front of the address: "(우)35208 ", "06236 ", "[135-080] ".
_ADDRESS_LEAD = re.compile(r"^(?:\(우\)\s*|우\s*[:)]\s*)?[\[(]?\d{3}-?\d{2,3}[\])]?\s+|^대한민국\s+")


@dataclass(frozen=True)
class Address:
    """A Korean address split at its administrative levels."""

    #: 시·도 in the short form (서울, 경기, 충북 …); None when the address does not start with one.
    sido: Optional[str]
    #: 시·군·구: "강남구", "수원시 영통구", "달성군". None for 세종 and when it cannot be read.
    sigungu: Optional[str]
    #: What follows: road, building, 읍·면·동.
    rest: str


def _text(value) -> str:
    """A cell as one line: None -> "", ㈜ -> (주), runs of whitespace -> one space."""
    return names.normalize_name("" if value is None else value)


def _is_district(token: str) -> bool:
    return len(token) >= 2 and token[-1] in "시군구"


def parse_address(text) -> Address:
    """시·도 and 시·군·구 of an address, from any of the usual spellings.

        parse_address("서울특별시 강남구 테헤란로 152")  -> Address("서울", "강남구", "테헤란로 152")
        parse_address("경기 수원시 영통구 신원로")       -> Address("경기", "수원시 영통구", "신원로")
        parse_address("전라북도 전주시 덕진구")          -> Address("전북", "전주시 덕진구", "")
    """
    cleaned = _text(text)
    previous = None
    while previous != cleaned:  # "(우)35208 대한민국 대전광역시 …"
        previous, cleaned = cleaned, _ADDRESS_LEAD.sub("", cleaned)
    tokens = cleaned.split()
    if not tokens:
        return Address(None, None, "")

    first = tokens[0].rstrip(",")
    sido = _SIDO_BY_SPELLING.get(first)
    after = tokens[1:]
    if sido is None and first == "광주시" and after and after[0] in _GWANGJU_GU:
        sido = "광주"
    if sido is None:
        for prefix in _SIDO_PREFIXES:  # "서울특별시강남구 …"
            if first.startswith(prefix) and len(first) > len(prefix):
                sido, after = _SIDO_BY_SPELLING[prefix], [first[len(prefix):], *after]
                break
    if sido is None:
        after = tokens  # "수원시 영통구 …": no 시·도, but the 시·군·구 is still there

    sigungu = None
    levels = [token.rstrip(",") for token in after[:2]]  # "강남구, 테헤란로 152"
    if sido != "세종" and levels and _is_district(levels[0]):
        sigungu, after = levels[0], after[1:]
        if sigungu.endswith("시") and len(levels) > 1 and levels[1].endswith("구") and _is_district(levels[1]):
            sigungu, after = f"{sigungu} {levels[1]}", after[1:]
    return Address(sido, sigungu, " ".join(after))


def _is_full_address(value: str) -> bool:
    """Starts with a 시·도 and goes on. A bare "서울" is as likely a 관할청 as an address."""
    address = parse_address(value)
    return address.sido is not None and bool(address.sigungu or address.rest)


# ---------------------------------------------------------------------------
# Columns
# ---------------------------------------------------------------------------

#: The fields a list is read into.
FIELDS = ("name", "address", "kind", "seats", "office", "number")
#: Header names for each field, most specific first. Compared with spaces removed and case folded.
HEADER_ALIASES = {
    "name": ("업체명", *roster.COLUMN_ALIASES["업체명"], "상호", "상호명", "법인명", "사업장명", "연구기관명",
             "company", "companyname", "firm", "firmname", "organization", "organisation", "name"),
    "address": ("소재지", *roster.COLUMN_ALIASES["소재지"], "도로명주소", "사업장주소", "본사주소",
                "address", "location", "addr"),
    "kind": ("업종구분", *roster.COLUMN_ALIASES["업종구분"], "type", "kind", "category"),
    "seats": ("배정인원", "현역배정인원", "seats", "allocation", "quota"),
    "office": ("관할청", "지방청", "관할지방청", "관할", "office", "jurisdiction"),
    "number": ("연번", "번호", "순번", "no", "no.", "number", "#"),
}
#: Stems accepted inside a longer header ("업체명(연구소)", "소재지 주소"). 번호 is left out: 전화번호.
HEADER_STEMS = {
    "name": ("업체명", "회사명", "기업명", "기관명", "상호", "법인명", "company"),
    "address": ("소재지", "주소", "address", "location"),
    "kind": ("업종",),
    "seats": ("배정인원",),
    "office": ("관할", "지방청"),
}
#: Headers that contain "주소" or "address" and are not a place.
_NOT_A_PLACE = ("메일", "홈페이지", "웹", "mail", "url", "web", "site", "ip")
#: What a firm's name looks like when the header does not say so.
NAME_MARKS = re.compile(
    names.ANY_LEGAL_FORM.pattern + r"|연구소|연구원|연구센터|대학원|대학교|기술원"
    r"|\b(?:Inc|Corp|Ltd|LLC|GmbH)\b",
    re.I,
)
#: Share of a column's non-empty values that must look the part.
ADDRESS_SHARE = 0.5
NAME_SHARE = 0.3
#: A header is looked for in this many rows from the top (a title line may come first).
HEADER_SEARCH_ROWS = 10
#: Lines of a text file read to tell a comma from a tab from neither.
SNIFF_LINES = 20


def _squash(header) -> str:
    return "".join(_text(header).lstrip("\ufeff").split()).casefold()


def _is_known_header(cell) -> bool:
    squashed = _squash(cell)
    return bool(squashed) and (
        any(squashed in aliases for aliases in HEADER_ALIASES.values())
        or bool(roster.YEARLY_ALLOCATION.match(squashed))
    )


def _share(values: pd.Series, test) -> float:
    filled = [value for value in values.map(_text) if value]
    return sum(1 for value in filled if test(value)) / len(filled) if filled else 0.0


def _best_by_content(frame: pd.DataFrame, taken: set, test, minimum: float) -> Optional[str]:
    """The free column whose values pass `test` most often; the leftmost on a tie."""
    best, best_share = None, 0.0
    for column in frame.columns:
        if column in taken:
            continue
        share = _share(frame[column], test)
        if share >= minimum and share > best_share:
            best, best_share = column, share
    return best


def detect_columns(frame: pd.DataFrame) -> dict[str, Optional[str]]:
    """Which column of `frame` holds each field of FIELDS (None when there is none).

    Headers decide first: an exact alias ("회사명", "Company Name", "26년 배정인원"),
    then an alias inside a longer header ("업체명(연구소)"). The address and the name
    are then looked for in the values: an address column is one where most values
    start with a 시·도 and go on, a name column one where values carry a legal form
    ((주), ㈜, 주식회사) or 연구소, 대학원 and the like.
    """
    columns = [str(column) for column in frame.columns]
    squashed = {column: _squash(column) for column in columns}
    found: dict[str, Optional[str]] = dict.fromkeys(FIELDS)
    taken: set = set()

    def claim(field: str, column: str) -> None:
        found[field] = column
        taken.add(column)

    for field in FIELDS:  # exact header
        candidates = [(alias, column) for alias in HEADER_ALIASES[field] for column in columns]
        for alias, column in candidates:
            if column not in taken and squashed[column] == alias:
                claim(field, column)
                break
        if found[field] is None and field == "seats":
            for column in columns:
                if column not in taken and roster.YEARLY_ALLOCATION.match(squashed[column]):
                    claim(field, column)
                    break

    for field, stems in HEADER_STEMS.items():  # alias inside a longer header
        if found[field] is not None:
            continue
        for stem in stems:
            match = next(
                (column for column in columns
                 if column not in taken and stem in squashed[column]
                 and not (field == "address" and any(word in squashed[column] for word in _NOT_A_PLACE))),
                None,
            )
            if match:
                claim(field, match)
                break

    if found["address"] is None:
        column = _best_by_content(frame, taken, _is_full_address, ADDRESS_SHARE)
        if column:
            claim("address", column)
    if found["name"] is None:
        column = _best_by_content(frame, taken, lambda value: bool(NAME_MARKS.search(value)), NAME_SHARE)
        if column:
            claim("name", column)
    if found["name"] is None:
        raise ListParseError(
            "업체명 열을 찾지 못했습니다. 열 이름을 '업체명'으로 바꾸거나 헤더 행을 추가해 주세요. "
            f"찾은 열: {', '.join(columns) or '(없음)'}"
        )
    return found


# ---------------------------------------------------------------------------
# Reading a table
# ---------------------------------------------------------------------------

TEXT_SUFFIXES = (".csv", ".tsv", ".txt")
EXCEL_SUFFIXES = (".xlsx", ".xls")
SUPPORTED_SUFFIXES = (*TEXT_SUFFIXES, *EXCEL_SUFFIXES, ".json", ".pdf")


def _decode(path: Path) -> str:
    payload = path.read_bytes()
    if payload[:2] in (b"\xff\xfe", b"\xfe\xff"):  # Excel's "유니코드 텍스트"
        return payload.decode("utf-16")
    for encoding in roster.ENCODINGS:
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ListParseError("파일 인코딩을 알 수 없습니다 (UTF-8 또는 CP949만 지원).")


def _is_header(cells: list, first: bool) -> bool:
    """A row of column names: two known names, or one that is not sitting in a row of data.

    One known name is not enough below the first row, and not next to an address or a
    legal form: a "No" in a yes/no column is data. A lone cell under a title line is a header.
    """
    filled = [_text(cell) for cell in cells if cell]
    known = sum(1 for cell in filled if _is_known_header(cell))
    if known != 1:
        return known >= 2
    if len(filled) == 1:
        return True
    return first and not any(_is_full_address(cell) or names.ANY_LEGAL_FORM.search(cell) for cell in filled)


def _looks_like_data(cells: list) -> bool:
    """A first row that is already a firm, so the file has no header.

    A number, an address or a legal form settles it. 연구소 or 대학원 alone does not:
    "연구소명" and "대학원" are headers, "AX연구소" and "한국과학기술원" are firms.
    """
    for cell in map(_text, cells):
        if cell.isdigit() or _is_full_address(cell) or names.ANY_LEGAL_FORM.search(cell):
            return True
        if NAME_MARKS.search(cell) and len(cell) >= 5 and not cell.endswith("명"):
            return True
    return False


def _unique_headers(cells: list) -> list:
    headers, seen = [], Counter()
    for position, cell in enumerate(cells, start=1):
        header = cell.lstrip("\ufeff") or f"col{position}"
        seen[header] += 1
        headers.append(header if seen[header] == 1 else f"{header}_{seen[header]}")
    return headers


def _table(rows: list) -> pd.DataFrame:
    """Rows of cells as a frame of strings, with the header row found and blank rows dropped."""
    rows = [[" ".join(str(cell if cell is not None else "").split()) for cell in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if not rows:
        return pd.DataFrame()
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]

    header_at = next(
        (index for index, row in enumerate(rows[:HEADER_SEARCH_ROWS]) if _is_header(row, first=index == 0)),
        None,
    )
    if header_at is None and _looks_like_data(rows[0]):
        headers, body = [f"col{position}" for position in range(1, width + 1)], rows
    else:
        header_at = header_at or 0
        headers, body = _unique_headers(rows[header_at]), rows[header_at + 1:]
        body = [row for row in body if row != rows[header_at]]  # the header repeated on a later page
    return pd.DataFrame(body, columns=headers, dtype=str)


def _names_only(lines: list) -> pd.DataFrame:
    """One name on each line. Every line is a firm, except a first line that is a column name."""
    lines = [" ".join(str(line).split()) for line in lines]
    lines = [line for line in lines if line]
    header = roster.REQUIRED_COLUMNS[0]
    if lines and _is_known_header(lines[0]):
        header, lines = lines[0].lstrip("\ufeff"), lines[1:]
    return pd.DataFrame({header: lines}, dtype=str)


def _read_text(path: Path) -> pd.DataFrame:
    text = _decode(path)
    sample = [line for line in text.splitlines() if line.strip()][:SNIFF_LINES]
    tabs = sum(1 for line in sample if "\t" in line)
    commas = sum(1 for line in sample if "," in line)
    # A delimiter is in nearly every line. A comma in a few lines is part of a name:
    # "(주)크래프톤(KRAFTON, Inc.) AI Research Center".
    if max(tabs, commas) * 2 <= len(sample):
        return _names_only(text.splitlines())
    delimiter = "\t" if tabs >= commas else ","  # a TSV's addresses may hold commas
    try:
        return _table(list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)))
    except csv.Error as exc:
        raise ListParseError(f"파일을 표로 읽을 수 없습니다: {exc}") from exc


def _read_excel(path: Path) -> pd.DataFrame:
    try:
        raw = pd.read_excel(path, header=None, dtype=str)
    except ImportError as exc:
        package = "openpyxl" if path.suffix.lower() == ".xlsx" else "xlrd"
        raise ListParseError(
            f"엑셀 파일을 읽으려면 {package} 패키지가 필요합니다. `uv add {package}` 로 설치한 뒤 다시 시도하거나, "
            "엑셀에서 CSV로 저장해 주세요."
        ) from exc
    except Exception as exc:  # a damaged or password-protected workbook
        raise ListParseError(f"엑셀 파일을 읽을 수 없습니다: {exc}") from exc
    return _table(raw.fillna("").values.tolist())


def _read_json(path: Path) -> pd.DataFrame:
    try:
        payload = json.loads(_decode(path))
    except json.JSONDecodeError as exc:
        raise ListParseError(f"JSON을 읽을 수 없습니다: {exc}") from exc
    if isinstance(payload, dict):
        payload = payload.get("firms")
    if isinstance(payload, list) and payload and all(isinstance(item, str) for item in payload):
        return _names_only(payload)
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise ListParseError('JSON은 객체의 목록이거나 {"firms": [...]} 형태여야 합니다.')

    def cell(value) -> str:
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return " ".join(str(value).split())

    headers = list(dict.fromkeys(str(key) for item in payload for key in item))
    rows = [[cell(item.get(key)) for key in headers] for item in payload]
    return pd.DataFrame(rows, columns=headers, dtype=str)


def _pdf_tables(path: Path) -> pd.DataFrame:
    """Every table pdfplumber finds, whatever its columns. A table without a header continues the last one."""
    from firm_analyzer.core import pdf_parser_rule

    headers: Optional[list] = None
    records, loose = [], []
    try:
        with pdf_parser_rule.pdfplumber.open(str(path)) as pdf:
            tables = [table for page in pdf.pages for table in page.extract_tables() if table]
    except Exception as exc:  # pdfplumber raises a zoo of types on a damaged file
        raise ListParseError(f"PDF를 읽을 수 없습니다: {exc}") from exc
    for table in tables:
        header_at, header = pdf_parser_rule.find_header_row(table)
        if header is not None:
            headers, table = _unique_headers(header), table[header_at + 1:]
        for row in table:
            cells = [pdf_parser_rule.clean_cell(cell) for cell in row or []]
            if not any(cells):
                continue
            if headers is None or len(cells) != len(headers):
                loose.append(cells)
            elif cells != headers:
                records.append(dict(zip(headers, cells)))
    if records:
        return pd.DataFrame(records, dtype=str).fillna("")
    return _table(loose)


def _reads_as_roster(frame: pd.DataFrame) -> bool:
    """`roster.extract_frame` labels cells by position when a header does not match; check it fits."""
    return (
        all(column in frame.columns for column in roster.REQUIRED_COLUMNS)
        and _share(frame["소재지"], _is_full_address) >= ADDRESS_SHARE
    )


def _read_pdf(path: Path, method: str, provider: Optional[str]) -> pd.DataFrame:
    if method != "rule":
        try:
            return roster.extract_frame(path, method, provider)
        except roster.RosterError as exc:
            raise ListParseError(str(exc)) from exc
        except Exception as exc:  # provider SDKs raise their own types
            raise ListParseError(f"AI 추출에 실패했습니다: {exc}") from exc
    try:
        frame = roster.extract_frame(path, "rule")
    except ValueError:  # RosterError (no 인원배정 table), or rows that are not six cells wide
        frame = None
    if frame is not None and _reads_as_roster(frame):
        return frame
    tables = _pdf_tables(path)
    if not tables.empty:
        return tables
    if frame is not None:
        return frame
    raise ListParseError("PDF에서 표를 찾지 못했습니다. 스캔 문서라면 --method llm 으로 다시 시도해 주세요.")


def load_table(path, method: str = "rule", provider: Optional[str] = None) -> pd.DataFrame:
    """The table in a list file, every cell a string, the header row as column names.

    `.csv`, `.tsv`, `.txt` (UTF-8 or CP949, comma or tab), `.xlsx`, `.xls`,
    `.json` (a list of objects, or `{"firms": [...]}`) and `.pdf`. `method`
    and `provider` only matter for a PDF: "rule" reads its tables with
    pdfplumber, "llm" sends it to the chosen provider (for scanned documents).
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ListParseError(f"지원하지 않는 파일 형식입니다: {suffix or path.name} ({', '.join(SUPPORTED_SUFFIXES)})")
    if not path.is_file():
        raise ListParseError(f"파일을 찾을 수 없습니다: {path.name}")
    if method not in roster.IMPORT_METHODS:
        raise ListParseError(f"method는 {' 또는 '.join(roster.IMPORT_METHODS)}여야 합니다.")

    if suffix in TEXT_SUFFIXES:
        frame = _read_text(path)
    elif suffix in EXCEL_SUFFIXES:
        frame = _read_excel(path)
    elif suffix == ".json":
        frame = _read_json(path)
    else:
        frame = _read_pdf(path, method, provider)
    if frame.empty:
        raise ListParseError(f"{path.name}에서 행을 찾지 못했습니다.")
    frame = frame.fillna("").astype(str)
    frame = frame.apply(lambda column: column.map(lambda value: " ".join(value.split())))
    frame.columns = [str(column) for column in frame.columns]
    return frame.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------

#: 배정인원 of a firm that hires from its 지방청's pool instead of holding seats of its own.
POOLED = "총괄배정"
_SEATS = re.compile(r"(\d[\d,]*)\s*명?")


@dataclass
class FirmRecord:
    """One row of a list, split into what it says."""

    #: The name as listed, spacing and compatibility characters (㈜) normalised.
    listed: str
    #: The company without legal form or lab; a university keeps its whole name.
    company: str
    #: The lab part of the name ("기업부설연구소"); "" when there is none.
    lab: str
    #: 주식회사, 유한회사, 재단법인 …; None when the name carries no mark.
    legal_form: Optional[str]
    #: A university, graduate school or 과학기술원.
    academic: bool
    #: `roster.firm_key(listed)`: matches the same row across lists.
    firm_key: str
    #: `roster.firm_key(company)`: groups the labs of one company.
    company_key: str
    address: str
    sido: Optional[str]
    sigungu: Optional[str]
    #: 업종구분 (중소기업, 중견기업, 대학원연구기관, 과기원 …).
    kind: str
    #: 배정인원 when it is a number.
    seats: Optional[int]
    #: 배정인원 says 총괄배정.
    pooled: bool
    #: 배정인원 as written ("2", "총괄배정", "한국과기원 포함").
    seats_text: str
    #: 관할청.
    office: str
    #: 연번.
    number: str


def parse_seats(text) -> tuple[Optional[int], bool]:
    """(seats, pooled) of a 배정인원 cell: "2" -> (2, False), "교육부 총괄배정" -> (None, True)."""
    cleaned = _text(text)
    if POOLED in cleaned.replace(" ", ""):
        return None, True
    match = _SEATS.fullmatch(cleaned)
    return (int(match.group(1).replace(",", "")), False) if match else (None, False)


def parse_firms(frame: pd.DataFrame, columns: Optional[dict] = None) -> list[FirmRecord]:
    """A FirmRecord for every row with a name. `columns` overrides `detect_columns`."""
    columns = {**dict.fromkeys(FIELDS), **(columns if columns is not None else detect_columns(frame))}
    name_column = columns["name"]
    if not name_column or name_column not in frame.columns:
        raise ListParseError(f"업체명 열이 없습니다: {name_column or '(지정되지 않음)'}")

    records = []
    for row in frame.to_dict(orient="records"):
        def cell(field: str) -> str:
            column = columns.get(field)
            return _text(row.get(column, "")) if column else ""

        listed = cell("name")
        if not listed or listed == _text(name_column):  # blank, or a header repeated mid-table
            continue
        name = names.split_firm_name(listed)
        address = parse_address(cell("address"))
        seats, pooled = parse_seats(cell("seats"))
        records.append(FirmRecord(
            listed=name.listed, company=name.company, lab=name.lab,
            legal_form=name.legal_form, academic=name.academic,
            firm_key=roster.firm_key(name.listed), company_key=roster.firm_key(name.company),
            address=cell("address"), sido=address.sido, sigungu=address.sigungu,
            kind=cell("kind"), seats=seats, pooled=pooled, seats_text=cell("seats"),
            office=cell("office"), number=cell("number"),
        ))
    return records


def records_frame(records: list[FirmRecord]) -> pd.DataFrame:
    """The records as a table, one column per FirmRecord field, for CSV output."""
    frame = pd.DataFrame([asdict(record) for record in records],
                         columns=[item.name for item in fields(FirmRecord)])
    frame["seats"] = frame["seats"].astype("Int64")  # 2, not 2.0, next to empty cells
    return frame


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def _counts(values) -> dict:
    """Value -> rows, most first; blanks left out."""
    counter = Counter(value for value in values if value)
    return dict(sorted(counter.items(), key=lambda item: (-item[1], item[0])))


def analyze(records: list[FirmRecord]) -> dict:
    """What a list holds: sizes, counts by region and kind, and rows worth a second look."""
    by_company: dict[str, list[FirmRecord]] = {}
    by_name: dict[str, list[FirmRecord]] = {}
    for record in records:
        by_company.setdefault(record.company_key, []).append(record)
        by_name.setdefault(record.firm_key, []).append(record)

    multi_lab = []
    for group in by_company.values():
        labs = list(dict.fromkeys(record.lab or record.listed for record in group if not record.academic))
        if len({record.firm_key for record in group if not record.academic}) > 1:
            multi_lab.append({"company": group[0].company, "labs": labs})
    multi_lab.sort(key=lambda item: (-len(item["labs"]), item["company"]))

    seats = [record.seats for record in records if record.seats is not None]
    return {
        "rows": len(records),
        "companies": len(by_company),
        "academic": sum(1 for record in records if record.academic),
        "by_sido": _counts(record.sido for record in records),
        "by_kind": _counts(record.kind for record in records),
        "by_office": _counts(record.office for record in records),
        "by_legal_form": _counts(record.legal_form for record in records),
        "no_legal_form": sum(1 for record in records if record.legal_form is None),
        "seats": {
            "total": sum(seats),
            "rows": len(seats),
            "pooled": sum(1 for record in records if record.pooled),
        },
        "multi_lab": multi_lab,
        "duplicates": [
            {"name": group[0].listed, "count": len(group),
             "rows": [{"listed": record.listed, "address": record.address} for record in group]}
            for group in by_name.values() if len(group) > 1
        ],
        "no_address": [record.listed for record in records if not record.address],
        "no_sido": [
            {"name": record.listed, "address": record.address}
            for record in records if record.address and record.sido is None
        ],
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _width(text: str) -> int:
    """Columns a string takes in a terminal: Hangul and other wide characters take two."""
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def format_table(rows: list, headers: Optional[list] = None, indent: str = "") -> str:
    """Rows as aligned plain text. Numbers are right-aligned."""
    table = [[("" if cell is None else str(cell)) for cell in row] for row in ([headers] if headers else []) + rows]
    if not table:
        return ""
    widths = [max(_width(row[index]) for row in table) for index in range(len(table[0]))]
    numeric = [
        bool(rows) and all(str(row[index]).replace(",", "").isdigit() for row in rows if str(row[index]))
        for index in range(len(table[0]))
    ]
    lines = []
    for row in table:
        cells = []
        for index, cell in enumerate(row):
            padding = " " * (widths[index] - _width(cell))
            cells.append(padding + cell if numeric[index] else cell + padding)
        lines.append((indent + "  ".join(cells)).rstrip())
    if headers:
        lines.insert(1, indent + "  ".join("-" * width for width in widths))
    return "\n".join(lines)


def _resolve(file: str) -> Path:
    path = Path(file).expanduser()
    if not path.is_absolute() and not path.exists():
        path = BASE_DIR / path
    return path


def _print_columns(frame: pd.DataFrame, columns: dict) -> None:
    by_column = {column: field for field, column in columns.items() if column}
    first = frame.iloc[0] if len(frame) else {}
    print(format_table(
        [[column, by_column.get(column, "-"), str(first.get(column, ""))[:40]] for column in frame.columns],
        ["Column", "Read as", "First value"],
    ))
    missing = [field for field in FIELDS if not columns.get(field)]
    if missing:
        print(f"\nNot found: {', '.join(missing)}")


#: Columns of the short table `firm-list parse` prints.
PREVIEW_FIELDS = ("company", "lab", "legal_form", "sido", "sigungu", "kind", "seats_text")
PREVIEW_ROWS = 20


def _print_records(records: list[FirmRecord]) -> None:
    rows = [[getattr(record, name) or "" for name in PREVIEW_FIELDS] for record in records[:PREVIEW_ROWS]]
    print(format_table(rows, list(PREVIEW_FIELDS)))
    if len(records) > PREVIEW_ROWS:
        print(f"… and {len(records) - PREVIEW_ROWS} more rows. Write them all with -o OUT.csv or --json.")
    else:
        print(f"{len(records)} rows.")


def _print_analysis(result: dict, source: str, show: int = 10) -> None:
    seats = result["seats"]
    print(f"List: {source}")
    print(format_table([
        ["Rows", result["rows"]],
        ["Distinct companies", result["companies"]],
        ["Universities and 과학기술원", result["academic"]],
        ["Seats (배정인원)", f"{seats['total']} in {seats['rows']} rows"],
        ["총괄배정 rows", seats["pooled"]],
    ]))
    for title, key in (("시·도", "by_sido"), ("업종구분", "by_kind"), ("관할청", "by_office"),
                       ("Legal form", "by_legal_form")):
        if not result[key]:
            continue
        rows = [[name, count] for name, count in result[key].items()]
        if key == "by_legal_form" and result["no_legal_form"]:
            rows.append(["(no mark)", result["no_legal_form"]])
        print(f"\n{title}")
        print(format_table(rows, indent="  "))

    multi = result["multi_lab"]
    print(f"\nCompanies with more than one lab: {len(multi)}")
    if multi:
        print(format_table(
            [[item["company"], len(item["labs"]), ", ".join(item["labs"])] for item in multi[:show]],
            indent="  ",
        ))
        if len(multi) > show:
            print(f"  … and {len(multi) - show} more (--json lists them all)")

    for title, key, text in (
        ("Names that match another row", "duplicates",
         lambda item: " = ".join(f"{row['listed']} ({row['address']})" for row in item["rows"])),
        ("Rows with no address", "no_address", str),
        ("Rows whose 시·도 could not be read", "no_sido", lambda item: f"{item['name']} ({item['address']})"),
    ):
        items = result[key]
        print(f"{title}: {len(items)}")
        for item in items[:show]:
            print(f"  {text(item)}")
        if len(items) > show:
            print(f"  … and {len(items) - show} more")


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Read a list of firms in any format, split its rows and summarise it")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_source(command, required: bool) -> None:
        if required:
            command.add_argument("file", help="CSV, TSV, XLSX, JSON or PDF list of firms")
        else:
            command.add_argument("file", nargs="?", default=None,
                                 help="List file (default: the active 인원배정 list)")
        command.add_argument("--method", choices=roster.IMPORT_METHODS, default="rule",
                             help="PDF extraction: rule (pdfplumber, free) or llm (for scanned PDFs)")
        command.add_argument("--provider", default=None, help="LLM provider for --method llm")

    cols = sub.add_parser("columns", help="Show which column was read as name, address and so on")
    add_source(cols, required=True)

    parse = sub.add_parser("parse", help="Split every row into company, lab, legal form, 시·도, 시·군·구 …")
    add_source(parse, required=True)
    parse.add_argument("-o", "--output", default=None, help="Write the rows to this CSV (UTF-8 with BOM)")
    parse.add_argument("--json", action="store_true", help="Print the rows as JSON")

    ana = sub.add_parser("analyze", help="Summarise a list: counts by 시·도, 업종구분, 관할청, labs per company")
    add_source(ana, required=False)
    ana.add_argument("--json", action="store_true", help="Print the analysis as JSON")

    args = parser.parse_args(argv)
    try:
        if args.file:
            source = _resolve(args.file)
        else:
            source = roster.active_roster_path()
            if source is None:
                raise ListParseError("data/ 에 명단이 없습니다. 파일을 지정하거나 firm-roster import 로 먼저 가져오세요.")
        frame = load_table(source, args.method, args.provider)
        columns = detect_columns(frame)

        if args.command == "columns":
            print(f"{source.name}: {len(frame)} rows")
            _print_columns(frame, columns)
            return 0

        records = parse_firms(frame, columns)
        if args.command == "parse":
            if args.output:
                output = Path(args.output).expanduser()
                output.parent.mkdir(parents=True, exist_ok=True)
                records_frame(records).to_csv(output, index=False, encoding="utf-8-sig")
                print(f"Wrote {len(records)} rows to {output}", file=sys.stderr if args.json else sys.stdout)
            if args.json:
                print(json.dumps([asdict(record) for record in records], ensure_ascii=False, indent=2))
            elif not args.output:
                _print_records(records)
        elif args.command == "analyze":
            result = analyze(records)
            if args.json:
                print(json.dumps({"source": source.name, **result}, ensure_ascii=False, indent=2))
            else:
                _print_analysis(result, source.name)
    except (ListParseError, roster.RosterError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
