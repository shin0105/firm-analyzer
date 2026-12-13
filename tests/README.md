# Test Files

Unit tests (no network, no API keys) plus a couple of manual scripts that do
hit live services.

## Unit tests

Run everything from the project root:

```bash
uv sync --extra dev   # once, installs pytest
uv run pytest
```

### test_llm_providers.py
Provider selection precedence (argument → `LLM_PROVIDER` → `config.yml` →
default), per-provider model resolution, and the tolerant JSON extraction that
handles each vendor's response style.

### test_segmentation.py
Taxonomy integrity (`taxonomy.yml`), prompt assembly, and the validation that
replaces model-invented labels with `unknown` instead of letting them into CSV
columns.

### test_pipeline.py
The filter → summarize hand-off (`data/filtered_firms.csv`), and summarize's
failure handling with stubbed search and LLM clients: a failed firm is skipped
and retried on the next run, a quota error stops the run without losing the
CSV rows already written, and an invented category id never becomes a
directory.

### test_resegment_export.py
`firm-segment` backfill (which firms it picks, where the 세분류 table goes,
`--relocate`, `--force`, failure and quota handling, `--dry-run`) and the
`firm-export` CSV rebuilt from the result folders.

### test_jobs.py
Background pipeline jobs: option validation (only fixed flags and checked ids
reach the command line), progress and summary parsing, log windowing, and the
runner against real `python -c` subprocesses — stdout streamed but stderr kept
out of the API, failure, cancel, timeout, and one job at a time. Also the
`/api/jobs` endpoints (create and poll, 400 on bad requests, 404 on unknown
jobs, and 409 for a second job or for switching the active list while a job
runs) and one real filter → summarize dry run in a throwaway project home.

### test_roster.py
The yearly 인원배정 list (`firm-roster`): column normalisation and aliases,
matching firm names across years, year detection, import (CP949 CSV, refusing
to overwrite, row-count warnings), compare, the active-list choice, a full
parse of the 2026 PDF in `data/`, and the `/api/rosters` endpoints. Also the
fallback of client-side routes to the built frontend.

### test_hiring.py
The 채용 공고 crawler and its analysis (`firm-hiring`), with no network: both
boards' list and posting pages read from fixtures in their shape (paging, a
page of another shape refused), contact names, phone numbers and e-mail
addresses never stored, 직무·역량·업무 유형 labels and the shipped
`job_roles.yml`, joining postings to the list (company part, several labs,
aliases, never a prefix), the store (first seen, closing, retention, an
unreachable board left alone), statistics, the crawl against fake boards
(posting pages read once, failures, dry run, relabel), the CLI, `/api/hiring`,
posting counts on firm rows, and the static export leaving the postings' text
out unless `hiring.public_excerpts` is set.

### test_careers.py
The reader of the listed firms' own careers pages (`firm-hiring crawl --source
careers`), with no network: which firms are read (trusted homepage, one site
per company, no universities), ranking the careers links of a homepage, the
readers for greetinghr, ninehire, recruiter.co.kr and firms' own pages from
fixtures in their shape (also a list on another page of the site, openings
linked one by one from a firm's page, a sitemap without postings), what is
refused as not an open posting (closed, past its deadline, stale, talent pools
and referral schemes), 전문연구요원 read from a posting's own
requirements only, the per-site registry (known postings and refused links not
opened again, a failing site keeping its postings), sites read in parallel, and
the crawl, `/api/hiring` (`careers_pages`) and `firm-hiring sites` on top.

### test_polite_fetch.py
The crawlers' HTTP client: robots.txt read once per site and obeyed, the pause
between two requests to the same site, one retry on a server error and none on
a refusal, error messages that carry no query, the replaceable User-Agent, and
UTF-8 or CP949 decoding. For reading many sites at once: forks that keep the
manners and add up their requests, one shared pace for the sites of a hosting
platform, https only (plain http and redirects to it refused), and a redirect to
another site checked against that site's robots.txt. A fake session and clock,
so no network and no waiting.

### test_listparse.py
`firm-list`: reading CSV (UTF-8, CP949), TSV, JSON, XLSX and PDF lists, finding
the name and address columns by header and by content, title rows and files
without a header, address spellings (시·도, 시·군·구), 총괄배정 and seat counts,
the analysis (companies with several labs, counts by region and kind), the CLI,
and the real 2026 CSV and PDF in `data/`.

### test_roster_web.py
Finding and fetching the yearly list on 병역일터 (`firm-roster find`, `fetch`,
`designated`) against inline pages and a fake session: the notice board, the
attachment, the directory of designated firms and a firm page without its
phone and fax numbers, refusing a download from another host or of another
type, robots.txt, and `import roster` not loading the network code.

### test_web_api.py
The Flask API through its test client: results and export endpoints, firm
search (`q`, each filter, 400 on unknown ids) and firm detail, including the
guard that only serves a firm folder directly inside its category (no "..",
separators or outward symlinks), the input checks on category ids and upload
filenames, the firm endpoints reading local folders even when
`app.data_source` is `supabase`, and the `firm-export-site` static snapshot.

### test_pdf_parser.py
The rule-based PDF parser's helpers: city extraction from addresses, column
mapping (`source:target`), header detection and column matching.

### test_webpage_finder.py
Structure and response handling for the webpage finder.

## Manual scripts (spend real API calls)

### live_provider_check.py
One small JSON round trip per configured provider. Providers without a key are
skipped, not failed.

```bash
uv run python tests/live_provider_check.py           # every configured provider
uv run python tests/live_provider_check.py gemini    # just one
```

### test_kakao_geocoding.py
Kakao Maps geocoding against sample Korean addresses. It has no test
functions, so `pytest` runs nothing from it; run it by hand. It loads `.env`
itself.

```bash
uv run python tests/test_kakao_geocoding.py
```

## Environment variables

Copy `.env.example` to `.env` and fill in what you need. Only the key for the
provider you actually select is required:

```
TAVILY_API_KEY=...          # search
LLM_PROVIDER=openai         # openai | claude | gemini | github
OPENAI_API_KEY=...          # if LLM_PROVIDER=openai
ANTHROPIC_API_KEY=...       # if LLM_PROVIDER=claude
GEMINI_API_KEY=...          # if LLM_PROVIDER=gemini
GITHUB_TOKEN=...            # if LLM_PROVIDER=github
KAKAO_REST_API_KEY=...      # geocoding only
```
