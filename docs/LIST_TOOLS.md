# List Tools

Two command-line tools for the lists of firms this project starts from. Both
are also plain Python modules.

| Tool | Module | What it is for |
|------|--------|----------------|
| `firm-list` | `src/firm_analyzer/core/listparse.py` | Read a list of firms in any common format, find the name and address columns, split every row into fields, and summarise the list. Reads files only. |
| `firm-roster find`, `fetch`, `designated` | `src/firm_analyzer/core/roster_web.py` | Find the yearly 전문연구요원 인원배정 notice on 병역일터 (work.mma.go.kr), download the list attached to it, and read 병역일터's directory of designated firms. |

`firm-roster import`, `list`, `compare` and `activate` are described in the main
README ("Updating the 전문연 list"). `firm-list` does not change `data/` or the
active list; it only reads.

`uv run python -m firm_analyzer.core.listparse …` is the same command as
`uv run firm-list …`.

## `firm-list`: read any list of firms

```bash
uv run firm-list columns list.xlsx                 # which column was read as what
uv run firm-list parse list.csv -o parsed.csv      # one row per firm, split into fields
uv run firm-list parse list.json --json            # the same rows as JSON
uv run firm-list analyze                           # summary of the active 인원배정 list
uv run firm-list analyze data/2025_전문연구요원_인원배정.csv --json
uv run firm-list parse scan.pdf --method llm --provider gemini   # a scanned PDF
```

`analyze` without a file reads the active list, the one `firm-roster list`
marks with `*`. `parse` without `-o` or `--json` prints the first 20 rows.
`-o` writes UTF-8 with a BOM, so Excel opens it correctly. Errors are printed
to stderr and the exit code is 1.

### Supported formats

| File | How it is read |
|------|----------------|
| `.csv`, `.tsv`, `.txt` | UTF-8 (with or without BOM), then CP949. Tab or comma is chosen by which one is in most of the first 20 lines. A file with neither is read as one name per line (a first line such as 업체명 is taken as the header). |
| `.xlsx`, `.xls` | First sheet, through pandas. `.xlsx` needs `openpyxl`, which is not a dependency of this project: without it the command says to run `uv add openpyxl`, or you can save the sheet as CSV. |
| `.json` | A list of objects, or `{"firms": [...]}` (the shape of the viewer's `firms.json`). A list of strings is read as names. |
| `.pdf` | First as a 인원배정 table (the same reader as `firm-roster import`). If the PDF is not in that shape, every table pdfplumber finds is read, and a table without a header row continues the one before it. `--method llm` sends the PDF to an LLM instead, for scanned documents. |

A title line above the header is skipped: the header is the first of the top
ten rows that holds two known column names (one is enough in the first row, or
when the cell stands alone). A file with no header row at all is accepted when
its first row is clearly data (a number, an address, or a name with a legal
form); its columns are then called `col1`, `col2`, ….

### How columns are found

Six fields are looked for: `name`, `address`, `kind`, `seats`, `office`,
`number`. `firm-list columns FILE` shows the result.

1. **Exact header.** Spaces and case are ignored.

   | Field | Headers |
   |-------|---------|
   | `name` | 업체명, 회사명, 기업명, 업체, 기관명, 상호, 상호명, 법인명, 사업장명, 연구기관명, Company, Company Name, Firm, Organization, Name |
   | `address` | 소재지, 주소, 소재지주소, 위치, 도로명주소, 사업장주소, 본사주소, Address, Location |
   | `kind` | 업종구분, 업종, 구분, Type, Kind, Category |
   | `seats` | 배정인원, 현역배정인원, any "26년 배정인원" or "2026년 배정인원", Seats, Allocation, Quota |
   | `office` | 관할청, 지방청, 관할지방청, 관할, Office, Jurisdiction |
   | `number` | 연번, 번호, 순번, No, Number, # |

   Earlier names win, so with both `Company` and `Name` the company column is
   the name.
2. **A known name inside a longer header**, such as "업체명(연구소)" or "사업장
   소재지(도로명)". 이메일주소 and 홈페이지 주소 are not taken as addresses, and
   전화번호 is not taken as a number.
3. **The values**, for the name and the address only. An address column is one
   where at least half of the values start with a 시·도 and go on ("서울특별시
   강남구 …"). A column of bare "서울", "경인" is a 관할청, not an address. A name
   column is the one where the most values (at least 30%) carry a legal form
   ((주), ㈜, 주식회사, (유), (재) …) or 연구소, 연구원, 대학원, 대학교, Inc., Ltd.

If no name column is found the list is refused, with the columns that were
seen. Rename the column to 업체명 and try again.

### What a parsed row contains

| Field | Example | Meaning |
|-------|---------|---------|
| `listed` | 어보브반도체(주) 서울연구소 | The name as listed, with ㈜ written as (주) and spacing normalised |
| `company` | 어보브반도체 | The company without legal form or lab. A university keeps its whole name. |
| `lab` | 서울연구소 | The rest of the name; empty when there is none |
| `legal_form` | 주식회사 | Spelled out; empty when the name has no mark |
| `academic` | false | A 대학교, 대학원 or 과학기술원 |
| `firm_key` | 어보브반도체서울연구소 | `roster.firm_key(listed)`: the key lists are compared on |
| `company_key` | 어보브반도체 | `roster.firm_key(company)`: the same for every lab of one company |
| `address` | 서울특별시 강남구 영동대로 | As listed |
| `sido` | 서울 | Short form: 서울, 부산, 대구, 인천, 광주, 대전, 울산, 세종, 경기, 강원, 충북, 충남, 전북, 전남, 경북, 경남, 제주 |
| `sigungu` | 강남구 | Also "수원시 영통구", "달성군". Empty for 세종. |
| `kind` | 중견기업 | 업종구분 |
| `seats` | 2 | 배정인원 when it is a number ("241명" is 241) |
| `pooled` | false | True when 배정인원 says 총괄배정 or 교육부 총괄배정 |
| `seats_text` | 2 | 배정인원 as written: "총괄배정", "한국과기원 포함", "미배정" |
| `office` | 서울 | 관할청 |
| `number` | 146 | 연번 |

The name is split by `core/names.py`, which follows the same rule as the
viewer's 병역일터 search link. The 시·도 is read from any spelling: 서울특별시,
서울시, 서울; 강원특별자치도, 강원도; 전북특별자치도, 전라북도; 세종특별자치시. A
postal code in front is ignored. "광주시 북구" is 광주; "경기도 광주시" is 경기.
An address that does not start with a 시·도 ("수원시 영통구 …") gets no `sido`,
and the analysis lists it.

### The analysis

`firm-list analyze` on the 2026 list (shortened):

```text
List: 2026_전문연구요원_인원배정.csv
Rows                         1005
Distinct companies           972
Universities and 과학기술원  122
Seats (배정인원)             777 in 115 rows
총괄배정 rows                889

시·도
  서울  482
  경기  277
  대전   72
  …

업종구분
  중소기업        772
  대학원연구기관  117
  중견기업        111
  과기원            5

Legal form
  주식회사      862
  유한책임회사    1
  유한회사        1
  (no mark)     141

Companies with more than one lab: 27
  에이치엘만도    4  Global R&D Center, Steering R&D Center, Suspension R&D Center, Reliability & Validation Test Center
  엘아이지넥스원  4  연구소, 생산기술연구소, 판교R&D센터, 판교연구소
  대원제약        3  서울연구소, 중앙연구소, 기술연구소
  …
Names that match another row: 1
  상명대학교(대학원) (서울특별시 종로구 홍지문2길) = 상명대학교대학원 (충청남도 천안시 동남구 상명대길)
Rows with no address: 0
Rows whose 시·도 could not be read: 0
```

How to read it:

- **Seats** adds up only the rows whose 배정인원 is a number. In 2026 those are
  the 과기원 (570) and the 중견기업 (207). The 889 총괄배정 rows have no number
  of their own. For a 중소기업 the seats belong to its 지방청 as a pool (993 in
  all for 2026, according to the notice), and a firm that applied hires from
  it. The 대학원연구기관 rows say 교육부 총괄배정.
- **Distinct companies** counts `company_key`, so a company with four labs
  counts once. It depends on the name split and is a close estimate, not an
  official figure.
- **Names that match another row** are rows with the same `firm_key`. The two
  상명대학교 graduate schools are different campuses whose names differ only by
  brackets. `firm-roster compare` and the viewer treat such rows as one firm.

`--json` prints the same analysis in full: `rows`, `companies`, `academic`,
`by_sido`, `by_kind`, `by_office`, `by_legal_form` (each most first),
`no_legal_form`, `seats` (`total`, `rows`, `pooled`), `multi_lab` (`company`,
`labs`), `duplicates`, `no_address`, `no_sido`.

### From Python

```python
from pathlib import Path
from firm_analyzer.core import listparse

frame = listparse.load_table(Path("list.xlsx"))        # DataFrame of strings
columns = listparse.detect_columns(frame)              # {"name": "회사명", "address": "주소", ...}
records = listparse.parse_firms(frame, columns)        # list[FirmRecord]
summary = listparse.analyze(records)                   # dict, as --json prints
listparse.records_frame(records).to_csv("parsed.csv", index=False)

listparse.parse_address("경기도 수원시 영통구 신원로 306")
# Address(sido="경기", sigungu="수원시 영통구", rest="신원로 306")
```

`parse_firms(frame, {"name": "x", "address": "y"})` skips detection when you
already know the columns. Everything that can go wrong with a file raises
`ListParseError`, with a message in Korean that is safe to show.

## The yearly list on 병역일터

### How the list is published

The 병무청 decides each year's 배정 in December and posts the result as a PDF
on its own 공지사항 and on 병역일터's 공지사항. On 병역일터 the six posts from
2020 to 2025 are all dated 29 to 31 December, each titled like "2026년도
전문연구요원 인원배정" (some with "안내" or "결과 알림" after it), written by 병무청,
with a file attached. The 2026 post attaches one PDF, "2026년 전문연구요원
인원배정 결과.pdf" (734KB).

Regional offices post notices with similar titles. The official list is
therefore the post whose author is 병무청 itself and whose title contains
"20NN년도 전문연구요원 인원배정".

### `firm-roster find`

```bash
uv run firm-roster find                # the newest official post and its attachment
uv run firm-roster find --year 2027    # exit code 1 until the 2027 list is posted
```

It searches 공지사항 by title for "전문연구요원 인원배정", prints every post found
(`*` marks the official ones), then opens the chosen post and prints its
address and attachments. When the year asked for is not there, it says so and
names the newest list that is.

### `firm-roster fetch`

```bash
uv run firm-roster fetch --dry-run             # show what would be downloaded
uv run firm-roster fetch                       # save the attachment in data/uploads/
uv run firm-roster fetch --year 2027 --import  # download, import and activate
uv run firm-roster fetch --out-dir ~/Downloads
```

- Only a `.pdf`, `.csv`, `.xlsx` or `.hwp` attachment is saved, only from
  `https://work.mma.go.kr/caisBYIS/…`, and only if the bytes are that kind of
  file. With several attachments a PDF or CSV named 인원배정 is preferred.
- The file is saved under a plain name (spaces become `_`, path parts and
  special characters are dropped). `data/uploads/` is git-ignored.
- `--import` runs `firm-roster import` on the file with the year from the
  post's title, so the new list becomes active and is compared with the
  previous one. A `.hwp` or `.xlsx` is downloaded but not imported.
- If `data/<year>_전문연구요원_인원배정.csv` already exists, `--import` downloads
  nothing and says so. `firm-roster fetch --import` can therefore be run again
  and again in late December: it does nothing until the new list appears. To
  replace a year, `fetch` without `--import`, then
  `firm-roster import <file> --year <year> --overwrite`.
- Exit code 1 means the list is not posted yet, the post has no usable
  attachment, or the site did not answer.

Check the first import of a year by eye: `firm-roster import` warns when the
last 연번 and the row count disagree.

### From Python

```python
from firm_analyzer.core import roster, roster_web
from firm_analyzer.utils.polite_fetch import PoliteFetcher

fetcher = PoliteFetcher()
post = roster_web.find_roster_announcement(fetcher, year=2027)   # None until it is posted
if post:
    attachment = roster_web.pick_roster_attachment(post.attachments)
    path = roster_web.download_roster(fetcher, attachment, roster.data_dir() / "uploads")
    roster.import_roster(path, year=post.year)
```

`find_announcements(fetcher, keyword, pages)` searches the board for any title,
and `announcement_detail(fetcher, post_id)` returns one post with its
attachments and text.

## The designated-firm directory

### Directory versus the yearly list

| | 인원배정 list (PDF) | 병역지정업체 검색 (directory) |
|---|---|---|
| Holds | The firms in that year's 배정 | Every firm designated for 전문연구요원 |
| Size | 1,005 rows for 2026 | 1,608 firms on 2026-12-12 |
| Changes | Once a year | Whenever a firm is designated or removed |
| Per firm | 업종구분, 소재지 (road only), 배정인원, 관할청 | 선정년도, 지방청, 채용유무; on the firm's page the full 주소, 업종, 기업규모, 연구분야 and headcounts |

The 2026 list holds only firms in that year's 배정, with a number or under
총괄배정. Firms that did not apply or were not given seats are in the directory
but not in that list. (The 2025 list still carried them, marked 미신청 or
미배정: 788 of its 1,895 rows.) The directory also shows firms already
designated for next year: on 2026-12-12 its first page had rows with 선정년도
2027.

### `firm-roster designated`

```bash
uv run firm-roster designated                          # data/designated_<YYYY-MM-DD>.csv
uv run firm-roster designated -o firms.csv --limit 50
uv run firm-roster designated --details                # also each firm's page: slow
```

| Column | From | Notes |
|--------|------|-------|
| 업체명, 선정년도, 관할청, 채용유무 | The directory | 관할청 is the page's 지방청 column |
| 업체코드 | The link to the firm's page | 병역일터's id (`byjjeopche_cd`) |
| 소재지, 업종, 기업규모, 연구분야 | The firm's page, with `--details` | 소재지 is the page's 주소 |
| 현역배정인원, 보충역배정인원, 현역편입인원, 보충역편입인원, 현역복무인원, 보충역복무인원 | The firm's page, with `--details` | Numbers without 명 |

The command stops at the last page, then compares the rows read with the
total the site states ("총 게시물 : 1,608건") and prints a warning when they
differ, for example because a firm was added during the run. Run it again in
that case. A firm page that cannot be read leaves its detail columns empty and
is named in a warning; after three failures in a row no more firm pages are
requested.

The output is a list like any other, so `uv run firm-list analyze
data/designated_2026-12-12.csv` works on it. A `--details` file has 업체명 and
소재지, so `firm-roster list` and the 전문연 명단 관리 page show it as a list. It is
never made active automatically.

Two things are not verified:

- 채용유무 was empty for all 100 firms on the page checked, so how a hiring
  firm is marked has not been seen. The text of the cell is kept, or an icon's
  label.
- On the one firm page checked (a 중소기업 on 총괄배정), 현역배정인원 read 241 and
  보충역배정인원 9999. These look like the pool's size and a placeholder, not the
  firm's own seats. Do not add the column up without checking.

From Python: `roster_web.crawl_designated(fetcher, details=False, limit=None)`
returns the table. `frame.attrs["stated_total"]` is the site's count and
`frame.attrs["warnings"]` the messages above.

## Crawling etiquette

All requests go through `PoliteFetcher` (`src/firm_analyzer/utils/polite_fetch.py`).

- **robots.txt** is requested once per run and obeyed. work.mma.go.kr had none
  on 2026-12-12, which allows everything; if one appears and disallows a page,
  the command stops with an error.
- **One request at a time, 1.5 s apart.** A 5xx answer is retried once; a 403
  or 404 is not.
- **User-Agent** is a generic crawler name. Set `CRAWL_USER_AGENT` to add a
  contact address if you run this regularly.
- **Nothing logs in.** Only public pages are read.

| Command | Requests | Time |
|---------|----------|------|
| `firm-roster find` | 3: robots.txt, one search page (ten posts a page, six posts today), the post. 2 when the list is not posted. | Seconds |
| `firm-roster fetch --dry-run` | 3 | Seconds |
| `firm-roster fetch` | 4: the same, and the attachment | Seconds |
| `firm-roster designated` | 18: robots.txt and 17 pages of 100 firms | About half a minute |
| `firm-roster designated --limit N` | robots.txt and one page per 100 firms | |
| `firm-roster designated --details` | 1,626: one more per firm | 40 minutes or more |

Run `--details` rarely, and not during office hours if you can avoid it. The
directory changes slowly; one full copy a year, next to the new list, is
enough for most uses.

**Phone and fax numbers are never stored.** A firm's page shows 전화번호 and
팩스번호. `--details` keeps only the columns listed above, and the tests check
that no phone number reaches the table. Do not add them.

**Name the source.** The lists and the directory are the 병무청's. Its
저작권정책 allows free use of the works it wholly owns under 공공누리 제1유형, which
requires attribution. When you publish anything made from these files, say
so, for example: "출처: 병무청 병역일터 (https://work.mma.go.kr), 2026-12-12 기준".
