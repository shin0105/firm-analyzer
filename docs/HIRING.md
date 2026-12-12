# Job Postings (채용 공고)

`firm-hiring` reads two public job boards, keeps the postings that belong to the
인원배정 list or are open to 전문연구요원, and labels each one with a 직무 (role),
the 역량 (skills) it asks for and the 업무 유형 (kinds of work) it describes. The
viewer shows them on the **채용 공고** page, on each firm's page, and on 개요.

It needs no API key and calls no AI model: a crawl costs a few hundred web
requests and nothing else.

```bash
uv run firm-hiring crawl      # read the boards (about 5 minutes the first time)
uv run firm-hiring stats      # 직무 and 역량 figures in the terminal
uv run firm-app               # http://localhost:8001/hiring
```

- [Which job sites are suitable](#which-job-sites-are-suitable)
- [What is read, kept and published](#what-is-read-kept-and-published)
- [Commands](#commands)
- [Keeping the site current](#keeping-the-site-current)
- [How a posting is joined to the list](#how-a-posting-is-joined-to-the-list)
- [직무, 역량 and 업무 유형](#직무-역량-and-업무-유형)
- [Data format](#data-format)
- [Limits](#limits)
- [Adding a board](#adding-a-board)

## Which job sites are suitable

Checked on 2026-12-12 by reading each site's `robots.txt`, its terms where they
are public, and the pages themselves with a plain crawler User-Agent. A site is
suitable when its postings can be listed without logging in, `robots.txt` does
not close those pages, the terms do not forbid it, and the postings say whether
they are for 전문연구요원.

| Site | robots.txt for job pages | Finding | Verdict |
|------|--------------------------|---------|---------|
| **병역일터** `work.mma.go.kr` (병무청) | No robots.txt | The 병무청's own board for designated firms. 채용공고 can be filtered to 전문연구요원 (about 50 postings at a time), each posting is tied to the designated lab, and the fields are structured (요원형태, 자격, 급여, 학력, 담당업무, 접수기간). 병무청's [copyright policy](https://www.mma.go.kr/contents.do?mc=usr0000284) frees the works it wholly owns (공공누리 제1유형, with attribution), but a posting's sentences are written by the firm, so only its facts and a link are published. | **Used**, facts and link only |
| **알앤디잡** `rndjob.or.kr` (KOITA 이공계인력중개센터) | Only `/upload_file/`, `/data/`, `/admCtl/`, `/includes/`, `/lib/` are closed | The board of 한국산업기술진흥협회 (KOITA), a non-profit association, for firms with a research lab. It has a 전문연구요원 채용관 (about 60 postings) and a general R&D listing (about 800, most relayed from 워크넷). Each card carries an NCS 직무 category. The terms bind members not to copy or hand on information without consent and forbid commercial use; the site forbids e-mail harvesting. | **Used**, facts and link only |
| 고용24 `work24.go.kr` (워크넷) | Not relevant: it has an API | Has an official OpenAPI for 채용정보 (needs a key from the site), so there is no reason to crawl its pages. Not tried. | Suitable through its API; not built |
| 사람인 `saramin.co.kr` | Search and posting pages are open | Pages answer a crawler, but the terms forbid reusing its information without consent, and it offers an official 채용정보 API (`oapi.saramin.co.kr`, needs a key). | Use the official API only; not built |
| 잡코리아 `jobkorea.co.kr` | Blocks AI crawlers | It sued 사람인 for crawling its postings and won: 서울중앙지법 2015가합517982 (2016-02), upheld on appeal as an infringement of database makers' rights, 서울고법 2016나2019365 (2017-04-06). | **Not suitable** |
| 인크루트 `incruit.com` | `Disallow: /` | Closed to all crawlers. | **Not suitable** |
| 원티드 `wanted.co.kr` | `/api`, `/search` closed | Also refuses non-browser clients (HTTP 403). | **Not suitable** |
| 점핏 `jumpit.saramin.co.kr` | Pages open | Pages are drawn in the browser from an API host that answers a crawler with HTTP 403. | Not suitable |
| 캐치, 잡플래닛 | Closed to crawlers | — | Not suitable |
| 로켓펀치 `rocketpunch.com` | Marks its content as not for AI training | Not tried further. | Not used |
| Each firm's own 채용 page | Varies per firm | About a thousand different sites, some on hosted career pages (greetinghr, ninehire …), each with its own layout and its own robots.txt. | Possible later, per platform |

So the crawler reads two boards, run by 병무청 and by KOITA, both of which mark
전문연구요원 postings themselves, and leaves the commercial boards alone.

Sources for the legal point: 법률신문 ([1](https://www.lawtimes.co.kr/news/articleView.html?idxno=98844),
[2](https://www.lawtimes.co.kr/news/articleView.html?idxno=121766)),
the judgments [2015가합517982](https://www.nepla.ai/case/서울중앙지방법원/2015가합517982) and
[2016나2019365](https://www.nepla.ai/case/서울고등법원/2016나2019365),
[바이라인네트워크](https://byline.network/2016/02/1-64/),
[비즈한국](https://www.bizhankook.com/bk/article/27377),
[한국경제](https://www.hankyung.com/article/202601040488i).
This is a reading of public sources, not legal advice; if you run a public copy,
check the terms of each board yourself.

## What is read, kept and published

**Read.** The list pages of both boards (병역일터: one page; 알앤디잡: one page of
its 전문연구요원 채용관 and about nine of its general listing), then the page of
each posting that is kept, once. Requests go one at a time with a 1.5-second
pause (`hiring.delay_seconds`), `robots.txt` is read first and obeyed, and the
User-Agent is a plain crawler name (`CRAWL_USER_AGENT` replaces it, for example
to add a contact address).

**Kept.** A posting is kept when its board marks it as open to 전문연구요원, or
when its firm is on the active 인원배정 list. Everything else on the general
listing is dropped. Of a kept posting:

| Kept | Not kept |
|------|----------|
| Title, firm, link, 등록일·마감일, 학력, 경력, 고용형태, 급여, 지역 (시·군·구), 모집인원, the board's 직무 line | The contact person, phone and fax numbers, e-mail addresses (removed from every field, and lines that give them are dropped) |
| 담당업무, 자격요건, 우대사항 lines, up to 12 each | The rest of the page: company introduction, benefits, images |
| The labels this project adds: 직무, 역량, 업무 유형, and the listed firm it belongs to | Street addresses |

**Where.** `firm_results/_hiring/postings.json`, inside the git-ignored results
folder, because the posting's sentences are third-party text.

**Published.** `firm-export-site` writes `data/hiring.json` for the static site
**without** the 담당업무, 자격요건 and 우대사항 lines: facts, labels and the link to
the original. The local app (`firm-app`) shows the lines, since they stay on
your machine. To publish them too, set `hiring.public_excerpts: true` in
`config.yml`; decide that against the boards' terms.

A posting that leaves its board is marked closed and kept for 180 days
(`hiring.retain_days`) as the firm's recent hiring history, then dropped. If a
board cannot be reached, its stored postings stay as they were.

## Commands

```bash
uv run firm-hiring crawl                  # both boards; reads the page of each new posting
uv run firm-hiring crawl --source mma     # 병역일터 only (rndjob: 알앤디잡 only)
uv run firm-hiring crawl --no-general     # skip 알앤디잡's general listing (9 fewer pages)
uv run firm-hiring crawl --dry-run        # list and match only: no posting page, nothing written
uv run firm-hiring crawl --details none   # list pages only; labels from the title and 직무 line
uv run firm-hiring crawl --refresh-details  # read every posting page again
uv run firm-hiring crawl --limit 5        # a trial run: 5 postings per board

uv run firm-hiring stats                  # 직무별 공고 수, 역량, 업무 유형, 학력·경력
uv run firm-hiring stats --json
uv run firm-hiring show 빅밸류            # one firm's postings with their text
uv run firm-hiring sources                # the boards and when each was last read
uv run firm-hiring relabel                # apply an edited job_roles.yml; reads no board
```

`crawl` prints progress and ends with a line such as
`Summary: 129 open postings, 0 closed kept, 129 posting pages read, 142 requests`.
It exits 1 only when every board failed. A later crawl reads the list pages
again but only the pages of postings it has not seen, so a routine refresh is
about a dozen requests plus the new postings.

Settings, in `config.yml` (defaults shown; `config.example.yml` has them):

```yaml
hiring:
  delay_seconds: 1.5      # pause between two requests to the same board
  include_general: true   # also read 알앤디잡's general R&D listing
  retain_days: 180        # how long a closed posting is kept
  public_excerpts: false  # publish the postings' own sentences on the static site
```

## Keeping the site current

Every page of the viewer ends with **데이터 기준**: the day of the newest firm
profile, the time of the last crawl, and for the static site the time it was
exported. The 채용 공고 page shows the crawl time at the top, and each board's
own time under the list.

Postings change daily, so crawl before each export:

```bash
uv run firm-hiring crawl
uv run firm-export-site          # writes data/hiring.json with the rest of the snapshot
```

then publish as described in [VERCEL_DEPLOY.md](VERCEL_DEPLOY.md). To crawl on a
schedule, run `firm-hiring crawl` from cron or launchd on the machine that holds
`firm_results/`; once a day is plenty for boards of this size.

## How a posting is joined to the list

The list names labs ("(주)빅밸류 부동산 빅데이터 연구소"); boards name companies
("주식회사 빅밸류"). A posting belongs to a listed firm when, ignoring legal
forms, spacing and punctuation:

1. its firm name is the listed name, or
2. its firm name is the company part of a listed name, or
3. the company part of its firm name is the company part of a listed name.

Only whole names are compared, so 캐리 does not match 캐리마. A company with
several labs on the list gets the posting on each. A university's institutes
match by their whole name only. The split of a name into company, lab and legal
form is `core/names.py`, shared with [`firm-list`](LIST_TOOLS.md).

Names no rule can join go in `data/hiring_aliases.csv`:

```csv
게시_이름,명단_이름,근거
바즈바이오메딕(주),기업부설연구소 R&D Center Bazbiomedic,"영문 이름의 한글 표기이고 소재지가 같음, 2026-12-12 확인"
```

To find candidates, run `firm-hiring crawl --dry-run` and look at the
전문연구요원 postings with no listed firm (`firms` is empty). Most are firms
designated after the list was made, which is correct; a few are spellings.

## 직무, 역량 and 업무 유형

All three are read from the posting's words with the keyword lists in
[`src/firm_analyzer/hiring/job_roles.yml`](../src/firm_analyzer/hiring/job_roles.yml).
The same input always gives the same labels.

| Label | Read from | Rule |
|-------|-----------|------|
| **직무** (one per posting) | Title, the board's 직무 line, then 담당업무·자격요건·우대사항 | A keyword in the title counts 3, in the 직무 line 2, in the text 1. The role with the highest total wins; a tie goes to the role listed first; no hit gives 기타. |
| **역량** (any number) | Title and 담당업무·자격요건·우대사항. If the page had none of those headings, the whole posting. | Every skill whose spelling occurs. Latin spellings match as whole words (`Java` is not found in `JavaScript`). |
| **업무 유형** (any number) | 담당업무 lines only | Every kind of work whose word occurs: 설계, 모델·알고리즘 개발, 실험·분석, 검증·평가 … |

The statistics (`firm-hiring stats`, the 채용 공고 page) are over postings that
are open now:

- **직무별 공고**: postings, 전문연구요원 postings and firms per role.
- **요구하는 역량**: per role, how many postings name each skill, counted over
  the postings whose page was read. Technical skills and working skills
  (논문, 영어, 협업 …) are shown apart.
- **하는 일**: per role, how many postings describe each 업무 유형, counted over
  the postings whose 담당업무 was found.
- **학력·경력**: the lowest degree accepted and the experience asked for.

To change a label, edit `job_roles.yml` (add a keyword, a skill, a role) and run
`uv run firm-hiring relabel`. Postings whose page had no recognisable headings
were labelled from text that is not kept; `relabel` leaves those and says how
many, and `crawl --refresh-details` reads them again.

## Data format

`firm_results/_hiring/postings.json`:

```json
{
  "schema": 1,
  "fetched_at": "2026-12-12T23:16:10+09:00",
  "sources": {"mma": {"fetched_at": "…", "ok": true, "listed": 51, "kept": 51, "error": null}},
  "postings": [{
    "id": "rndjob:00172850", "source": "rndjob",
    "url": "https://www.rndjob.or.kr/info/sp_eview01.asp?gno=00172850",
    "title": "…", "company": "주식회사 빅밸류", "senmun": true,
    "posted": "2026-12-08", "closes": "2027-03-31",
    "career": "new", "education": "master", "employment": "병역특례",
    "salary": "4,000만원 ~ 4,200만원", "location": "서울 성동구", "headcount": "1명 모집",
    "field": "정보통신(ICT) > 데이터분석, 기타",
    "role": "ai_data", "skills": ["Python", "LLM"], "tasks": ["설계", "검증·평가"],
    "duties": ["…"], "requirements": ["…"], "preferred": ["…"],
    "detailed": true, "firms": ["(주)빅밸류 부동산 빅데이터 연구소"],
    "first_seen": "…", "last_seen": "…", "open": true
  }]
}
```

`career` is `new`, `experienced`, `both` or `any`; `education` is the lowest
degree accepted (`any`, `high_school`, `associate`, `bachelor`, `master`,
`doctor`); `role` is an id from `job_roles.yml` or `other`.

`GET /api/hiring` (and `data/hiring.json` in the static site) returns
`fetched_at`, `sources` (name, operator, address and last crawl of each board),
`roles`, `stats` and `postings`, with each posting's `firms` turned into
`{"name": <result folder>, "category_id": …}` so the viewer can open the firm.
Rows of `/api/firms` carry `postings`, the firm's open postings, and
`/api/results/summary` carries `overview.updated` (`profiles`, `hiring`,
`snapshot`).

In Python:

```python
from firm_analyzer.config import load_config
from firm_analyzer.hiring import store

stored = store.load_store(load_config())
figures = store.statistics(stored["postings"])     # what `firm-hiring stats` prints
by_firm = store.by_firm(stored["postings"])        # firm_key -> postings
```

## Limits

- Only what the two boards carry. A firm that hires through its own site or a
  commercial board does not appear.
- The same job posted on both boards is two postings. 알앤디잡 also lists some
  jobs twice, once in its 전문연구요원 채용관 and once in the general listing.
- Labels are keyword matches. A posting that asks for something in words the
  lists do not have is not counted, and a word used in passing is.
- 알앤디잡 relays many postings from 워크넷 with terse titles and no sections;
  those get a role from the title and few skills.
- A posting's page is read once. A firm that edits a posting afterwards is not
  re-read until `--refresh-details`.
- Board pages change. A list page the reader no longer recognises stops that
  board with a message instead of storing wrong rows; a posting page it does not
  recognise is reported as a warning and the posting is kept from its list row.

## Adding a board

A board is a class in `src/firm_analyzer/hiring/sources.py` with `id`, `name`,
`operator`, `home`, `list(fetcher, progress) -> list[Posting]` and
`detail(fetcher, posting) -> str` (fills the posting from its page and returns
the page's text for labelling). Add it to `all_sources()`. Before adding one,
check its `robots.txt` and terms as in the table above, take every page through
`PoliteFetcher`, and add fixtures in the shape of its pages to
`tests/test_hiring.py`.
