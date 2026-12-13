# Job Postings (채용 공고)

`firm-hiring` reads two public job boards and the listed firms' own careers
pages, keeps the postings that belong to the 인원배정 list or are open to
전문연구요원, and labels each one with a 직무 (role), the 역량 (skills) it asks for
and the 업무 유형 (kinds of work) it describes. The viewer shows them on the
**채용 공고** page, on each firm's page, and on 개요.

It needs no API key and calls no AI model: a crawl costs web requests and
nothing else.

```bash
uv run firm-hiring crawl      # the boards (about 5 minutes) and the firms' careers pages (about 35 minutes the first time)
uv run firm-hiring stats      # 직무 and 역량 figures in the terminal
uv run firm-app               # http://localhost:8001/hiring
```

- [Which job sites are suitable](#which-job-sites-are-suitable)
- [What is read, kept and published](#what-is-read-kept-and-published)
- [The firms' own careers pages](#the-firms-own-careers-pages)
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
| **Each firm's own 채용 page** | Varies per firm; each site's is read and obeyed | Hundreds of different sites. Some are on hosted career pages (greetinghr, ninehire, recruiter.co.kr) that embed their openings as data; the rest have their own layouts. | **Used** since 2026-12-13, see [The firms' own careers pages](#the-firms-own-careers-pages) |

So the crawler reads two boards, run by 병무청 and by KOITA, both of which mark
전문연구요원 postings themselves, then each listed firm's own careers page, and
leaves the commercial boards alone.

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
to add a contact address). The firms' own pages are read with the same manners,
as described [below](#the-firms-own-careers-pages).

**Kept.** A posting is kept when its board marks it as open to 전문연구요원, or
when its firm is on the active 인원배정 list. Everything else on the general
listing is dropped. A posting on a listed firm's own careers page is kept,
whatever the job. Of a kept posting:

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
board cannot be reached, its stored postings stay as they were; the same holds
for one firm's site that does not answer.

## The firms' own careers pages

The two boards carry postings of 58 companies on the list. Most firms hire
through their own site, so `firm-hiring crawl` also goes from each firm's
homepage to its careers page and reads the openings there
(`src/firm_analyzer/hiring/careers.py`, source id `careers`).

```
homepage (webpage.json)  →  careers link  →  openings  →  each opening's page
```

**Which firms.** A firm on the active list whose result folder has a
`webpage.json` with `"confidence": "high"` (set `hiring.careers_min_confidence:
low` to read the less certain ones too; a wrong homepage would show another
company's openings under the firm). Labs of one company share a site and its
postings. A university's labs are left out: the university's site hires for the
university. No search is run and no API is called to find a homepage.

**Manners.**

- **https only.** A homepage recorded as `http://` is tried over https; one
  that answers only over plain http, or with a broken certificate, is skipped,
  and so is a redirect to plain http.
- `robots.txt` of every site is read and obeyed, also of the site a link
  redirects to.
- One request at a time per site, 1.5 seconds apart (`hiring.delay_seconds`),
  8 sites at a time (`hiring.careers_workers`). All sites of one hosting
  platform count as one site: they are read one after another at that pace.
- A page is given 20 seconds and is not retried.
- Nothing logs in, fills a form or runs a page's scripts. A careers page that is
  drawn in the browser from an API is not read; the firm then gets the link only.

**Finding the careers page.** The links of the homepage are ranked: a known
recruiting platform or a `career.`/`recruit.` subdomain first, then a link named
like a list of openings (채용공고, Jobs, Open positions), then one named 채용 or
Careers, then an address with `recruit` or `career` in it. Links to 복리후생 or
인재상 pages, news, sign-up pages, files and other companies' sites (LinkedIn,
사람인, 잡코리아, 원티드, Notion) are not followed, nor is a platform's own
site (the "Powered by" link under a careers page). If the page reached shows no
openings but links on to a platform or to "채용공고 보기", that link is followed
once. A homepage that is itself the firm's careers site is read as one. What was found is kept per site in `firm_results/_hiring/careers_sites.json`,
so the homepage is looked at again only after 30 days
(`hiring.careers_recheck_days`) and only when no working careers page is known,
or with `--rediscover`.

**Reading the openings** depends on where the careers page lives:

| Careers page | Firms (2026-12-13) | `robots.txt` | How the openings are read |
|--------------|--------------------|--------------|---------------------------|
| **greetinghr** (`*.career.greetinghr.com`, or the firm's own domain served by it) | 65 | `Allow: /` for crawlers in general, with the signal `search=yes, ai-train=no`; crawlers that collect AI training data are named and closed out | The careers page embeds its list of openings (title, 직군, 경력, 고용형태, 근무지, dates); when the page reached has none, the site's page named for them (채용 중인 직무, Positions) is read instead. Each opening's page embeds its text. A firm's own page that links to its openings one by one is read opening by opening. |
| **ninehire** (`*.ninehire.site`, or the firm's own domain) | 33 | `/api/`, `/service/` and filtered or paged addresses are closed; a sitemap is given | The site's `sitemap.xml` lists the postings; a site that leaves them out shows its newest ten on its list page. Each posting's page embeds its fields and text; closed ones are skipped and remembered. |
| **recruiter.co.kr** | 13 | Open, except attachments and resources; a sitemap is given | The SEO sitemap lists the postings. A posting's page is drawn in the browser, so only its title is read. |
| **The firm's own page** | 228 | Per site | Links whose text reads like a job title, checked one by one (below). |
| Notion, 사람인, 원티드, 잡코리아, LinkedIn | — | — | Not read. |

The greetinghr signal is taken to mean what it says: these pages may be indexed
for finding them and may not be used to train a model. This crawler builds an
index of openings (facts and a link back) and involves no model, and by default
the postings' own sentences are not published.

**A firm's own page** has no fixed shape, so the reader is strict and prefers
missing a posting to showing something that is not one:

1. A link is a candidate when it is outside the page's navigation, header and
   footer, its text has a job word (연구원, 엔지니어, 개발자, 채용, Engineer …) and is
   not a page about the hiring process, benefits, news or interviews, is not
   marked 마감, and does not date itself to an earlier year or a past deadline.
   Standing invitations are not openings on any platform: talent-pool
   registrations (인재풀), 커피챗, referral schemes (추천 채용).
2. Each candidate is opened (at most 25 per firm). It is kept when the page
   shows at least two signs of a posting (the headings postings have: 담당업무,
   자격요건, 우대사항, 전형절차 …; a 접수기간 that has not ended) or `JobPosting`
   markup, does not say it is closed, its deadline has not passed, and it was
   not posted over a year ago without a deadline. A posting published as a
   picture is kept by its deadline, with its title only.
3. A link that fails is remembered and not opened again for 30 days.

**전문연구요원.** Boards mark such postings themselves; a firm's page does not.
A posting from a firm's page is marked when its title, or its own 자격요건 or
우대사항, says 전문연구요원 (or 병역특례 without 산업기능요원), or when greetinghr
lists its 고용형태 as 병역특례. A firm's introduction saying it is a 병역지정업체
does not count, since it stands under every opening. The mark is worked out
from what is stored, so `firm-hiring relabel` applies a changed rule without
reading the pages again.

**First run, 2026-12-13.**

| | Companies |
|---|---|
| With a trusted homepage | 629 |
| Homepage not readable | 40 (closed by `robots.txt` 14, a broken https certificate 13, refused with HTTP 403 9, no connection 2, a server error 1, plain http only 1) |
| No careers link on the homepage | 250 |
| Careers page found | 339 (own page 228, greetinghr 65, ninehire 33, recruiter.co.kr 13) |
| … with open postings read | 122 (own page 24, greetinghr 61, ninehire 27, recruiter.co.kr 10) |

1,511 open postings were read (greetinghr 940, ninehire 348, recruiter.co.kr 103, firms' own pages 117), 70 of them marked 전문연구요원. Entries of the list with an open posting went from 60 (the boards alone) to 181.

```bash
uv run firm-hiring crawl --source careers            # only the firms' pages
uv run firm-hiring crawl --source careers --limit 20 # a trial run: the first 20 firms
uv run firm-hiring crawl --rediscover                # look for every careers link again
uv run firm-hiring sites                             # the careers page found per firm, and what was read
uv run firm-hiring sites --missing                   # firms without one, and why
```

The first run reads every homepage and every opening (about 35 minutes, about
4,000 requests). Later runs read one or two pages per firm plus the pages
of new openings (about 10 minutes, 1,200 requests). On each firm's page the viewer links to the careers page that
was found, whether or not openings could be read from it, unless the page was
gone or unreachable when last read.

## Commands

```bash
uv run firm-hiring crawl                  # both boards and the firms' careers pages; reads each new posting's page
uv run firm-hiring crawl --source mma     # 병역일터 only (rndjob: 알앤디잡 only, careers: the firms' pages only)
uv run firm-hiring crawl --no-general     # skip 알앤디잡's general listing (9 fewer pages)
uv run firm-hiring crawl --dry-run        # list and match only: no posting page, nothing written
uv run firm-hiring crawl --details none   # list pages only; labels from the title and 직무 line
uv run firm-hiring crawl --refresh-details  # read every posting page again
uv run firm-hiring crawl --limit 5        # a trial run: 5 postings per board, 5 firms' careers pages
uv run firm-hiring crawl --rediscover     # look for every firm's careers link again

uv run firm-hiring stats                  # 직무별 공고 수, 역량, 업무 유형, 학력·경력
uv run firm-hiring stats --json
uv run firm-hiring show 빅밸류            # one firm's postings with their text
uv run firm-hiring sources                # the sources and when each was last read
uv run firm-hiring sites                  # the careers page found for each firm (--missing: firms without one)
uv run firm-hiring relabel                # apply an edited job_roles.yml; reads no board
```

`crawl` prints progress and ends with a line such as
`Summary: 129 open postings, 0 closed kept, 129 posting pages read, 142 requests`.
It exits 1 only when every source failed. A later crawl reads the list pages
again but only the pages of postings it has not seen, so a routine refresh of
the boards is about a dozen requests plus the new postings.

Settings, in `config.yml` (defaults shown; `config.example.yml` has them):

```yaml
hiring:
  delay_seconds: 1.5      # pause between two requests to the same board
  include_general: true   # also read 알앤디잡's general R&D listing
  retain_days: 180        # how long a closed posting is kept
  public_excerpts: false  # publish the postings' own sentences on the static site
  careers: true                 # also read the listed firms' own careers pages
  careers_min_confidence: high  # homepages trusted for that: high, or low for all recorded ones
  careers_workers: 8            # firms' sites read at the same time
  careers_recheck_days: 30      # days before a homepage is searched for its careers link again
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
`firm_results/`; once a day is plenty for boards of this size, and the firms'
pages need no more than that either.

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
| **직무** (one per posting) | Title, the board's 직무 line, then 담당업무·자격요건·우대사항 | A job name in the title decides (`title_keywords`: Sales, 마케터, HR, Product Manager, Product Designer …), because an "AI Sales Manager" sells, whatever technology its text names. Otherwise a keyword in the title counts 3, in the 직무 line 2, in the text 1; the role with the highest total wins; a tie goes to the role listed first; no hit gives 기타. |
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

A posting from a firm's own page has `"source": "careers"`, an id of
`careers:<host>:<the page's own number>`, the company part of the listed name
as `company`, and no `education`, `salary` or `headcount` (careers pages rarely
state them as fields).

`firm_results/_hiring/careers_sites.json`, one entry per site (the homepage's
host without `www.`):

```json
{
  "schema": 1,
  "sites": {
    "example.co.kr": {
      "company": "예시", "homepage": "https://www.example.co.kr/",
      "firms": ["(주)예시 기업부설연구소"],
      "careers_url": "https://example.career.greetinghr.com/ko/home", "platform": "greetinghr",
      "checked_at": "2026-12-13", "error": null,
      "rejected": {}, "postings": 7
    }
  }
}
```

`platform` is `greetinghr`, `ninehire`, `recruiter` or `page`; `error` is why
the site could not be read last time (`robots.txt`, `HTTP 403`, `https 인증서
오류` …); `rejected` holds links that were opened and were not open postings,
with the day they were tried.

`career` is `new`, `experienced`, `both` or `any`; `education` is the lowest
degree accepted (`any`, `high_school`, `associate`, `bachelor`, `master`,
`doctor`); `role` is an id from `job_roles.yml` or `other`.

`GET /api/hiring` (and `data/hiring.json` in the static site) returns
`fetched_at`, `sources` (name, operator, address and last crawl of each source;
the firms' pages are one source with no address), `roles`, `stats`, `postings`
and `careers_pages`, with each posting's `firms` turned into
`{"name": <result folder>, "category_id": …}` so the viewer can open the firm.
`careers_pages` lists `{"firms", "url", "platform", "postings"}` for every firm
whose careers page was found.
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

- Only what the two boards and the readable careers pages carry. A firm that
  hires only through a commercial board, Notion or a page drawn in the browser
  does not appear; where its careers page was found, the firm's page links to it.
- Of the 629 companies with a trusted homepage, 40 could not be read (closed
  by `robots.txt` 14, a broken https certificate 13, refused with HTTP 403 9,
  no connection 2, a server error 1, plain http only 1) and 250 show no careers
  link on their homepage. `firm-hiring sites --missing` lists them.
- A firm's own page is read by rule of thumb. Openings written as images, as
  one long page without links, or in an unusual layout are missed. Where no
  platform gives the facts, `경력`, `근무지` and the dates are read from the
  title and the page and may be absent.
- recruiter.co.kr postings have a title only.
- Careers pages list every job, not only research ones: sales, marketing and
  HR openings are kept and labelled 연구기획·사업·경영 or 디자인. Only postings that
  say so are marked 전문연구요원, so the mark is missing where a firm takes
  전문연구요원 without writing it.
- Firms leave openings up for years ("상시채용"). A posting is open as long as
  its page lists it; the 등록일 shows how old it is.
- The same job posted on both boards is two postings, and so is a job on a
  board and on the firm's own page. 알앤디잡 also lists some jobs twice, once in
  its 전문연구요원 채용관 and once in the general listing.
- Labels are keyword matches. A posting that asks for something in words the
  lists do not have is not counted, and a word used in passing is.
- 알앤디잡 relays many postings from 워크넷 with terse titles and no sections;
  those get a role from the title and few skills.
- A posting's page is read once. A firm that edits a posting afterwards is not
  re-read until `--refresh-details`.
- Board pages change. A list page the reader no longer recognises stops that
  board with a message instead of storing wrong rows; a posting page it does not
  recognise is reported as a warning and the posting is kept from its list row.
  A platform's careers page in a new shape is recorded as that site's error
  (`firm-hiring sites`), and the firm's stored postings stay as they were.

## Adding a board

A board is a class in `src/firm_analyzer/hiring/sources.py` with `id`, `name`,
`operator`, `home`, `list(fetcher, progress) -> list[Posting]` and
`detail(fetcher, posting) -> str` (fills the posting from its page and returns
the page's text for labelling). Add it to `all_sources()`. Before adding one,
check its `robots.txt` and terms as in the table above, take every page through
`PoliteFetcher`, and add fixtures in the shape of its pages to
`tests/test_hiring.py`.

A recruiting platform is a reader in `src/firm_analyzer/hiring/careers.py`: a
pattern in `ATS_HOST` (or a marker in `platform_of` for firms' own domains), a
function that turns its pages into `Posting`s, and a method on `CareersSource`
registered in `_reader`. Sites of one platform are read through one connection
with a shared pace. Fixtures go in `tests/test_careers.py`.
