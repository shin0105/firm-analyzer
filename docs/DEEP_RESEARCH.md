# Deep research method · `deep-research-v1`

How the "deep research" firm profiles are produced, and how each one records
**when** and **how** it was made. This file is the method's record: any change
to the steps below bumps the version (`deep-research-v2`, …), and every output
names the version it was produced with.

> [!WARNING]
> Output is AI-generated from public web sources (see [DISCLAIMER.md](../DISCLAIMER.md)).
> Each profile carries the standard AI notice and lists the sources it was built
> from. It is never committed to this repository: output goes to
> `firm_results_deep/`, which is git-ignored.

## How it differs from the pipeline

| | Pipeline (`firm-summarize`) | `deep-research-v1` |
| --- | --- | --- |
| Who | API model (`config.yml`, e.g. Gemini Flash-Lite) | Claude Code (`claude-opus-5-5`), run interactively in a session |
| Searches | 1 Tavily query, 5 results | 사람인 company card + official site + 2–4 targeted searches |
| Reads pages | No (search snippets only) | Yes: the firm's own site and the pages it cites |
| Identity check | None | Name + roster address + business must agree |
| Categories | 5-axis taxonomy | 5-axis taxonomy **+ 사람인 업종** (`job_industry`) |
| Provenance | none | `researched_at`, method version, every query and URL with access time |

## Inputs

- The active 인원배정 list (`data/<year>_전문연구요원_인원배정.csv`): 업체명, 업종구분, 소재지.
- [`taxonomy.yml`](../taxonomy.yml), including the `job_industry` block, a copy of
  사람인's 업종 tree. Its `source` and `captured_at` fields record where and when the
  tree was copied from (https://www.saramin.co.kr/zf_user/jobs/list/industry,
  2026-11-14).

## Tools used

- **WebSearch**, for finding the official site, news and research topics.
- **Browser** (the Claude desktop app's built-in browser), for reading 사람인's company
  card and the firm's own pages. Browsing is human-paced and limited to the firms
  being researched. No scraper is added to this repository.
- **Repository code**, for validation only: `segmentation.validate_segmentation`
  and `results.collect_records`.

## Protocol (per company)

1. **Normalise the name.** Strip the lab suffix (기업부설연구소, 부설연구소, R&D센터,
   기술연구소, 중앙연구소 …) and the legal form ((주), 주식회사) to get the company name.
2. **사람인 company card.** Search `saramin.co.kr/zf_user/search/company?searchword=<name>`.
   Pick the result whose address matches the roster 소재지. From it, record 설립일,
   대표자, registered 업종, 매출 (with year), 평균연봉, address, and the number of
   open postings (병역특례 postings noted separately).
3. **Official site.** Find the homepage and read its company, product/technology,
   and careers pages.
4. **Targeted searches (2–4).** Cover products and technology, recent news (funding,
   IPO, partnerships, contracts), research areas, and 전문연구요원/병역특례 hiring.
   Open the results that matter instead of relying on snippets.
5. **Disambiguation.** Name, address and line of business must agree across
   sources. If they don't, or a same-name company exists, say so and set
   confidence to `low`.
6. **Classify.** Place the firm on every axis in `taxonomy.yml`. For 사람인 업종,
   follow `job_industry_rules`. The label follows what the firm actually sells.
   The registered 업종 is a KSIC name and is often just "연구개발업" for R&D firms,
   so it is recorded as `registered_industry` evidence and never copied in as the label.
7. **Write and validate.** Write the files below. `segmentation.json` must be
   unchanged by `validate_segmentation`, which means every id comes from the taxonomy.
8. **Log the run.** `deep_research_log.py finish`, then `run-log` rebuilds
   `firm_results_deep/RUN_LOG.md` with one line per firm.

### Universities (대학원연구기관), per lab

The roster lists a whole graduate school, e.g. 가천대학교대학원. Within the chosen
field, research is done **per lab**:

1. Find the departments and labs in the field from the university and department
   sites.
2. For each lab, record the PI, research topics, recent papers or projects (with
   year), the lab site, and any recruiting notice.
3. Write `labs/<lab>.md` per lab and a school-level `summary.md` index. Both carry
   the same provenance fields as company profiles.

## Output

```
firm_results_deep/
  RUN_LOG.md                       one line per researched firm/lab
  PILOT_REPORT.md                  old vs new comparison (pilot only)
  <legacy_category>/<roster name>/
    summary.md                     profile (header, AI notice, sections, sources)
    segmentation.json              taxonomy record incl. job_industry
    research_log.json              full provenance
    labs/<lab>.md                  universities only
```

`<legacy_category>` follows the sector's `legacy_category` in `taxonomy.yml`, the
same rule the pipeline uses, so the viewer and the export can read the folder.

### `summary.md`

The header lines are the ones `results.parse_summary_header` reads:

```
# <roster name>

**Address:** <roster 소재지>
**Category:** <legacy category name>
**Researched:** 2026-11-14 23:50 KST
**Method:** deep-research-v1 (Claude Code, in-session)
**Official Webpage:** [url](url)

> ⚠️ **AI 생성 콘텐츠** — …            (notice.AI_NOTICE_MARKDOWN)

## 세분류 (Segmentation)               (segmentation.segmentation_markdown)
## 한줄 요약
## 사업 분야
## 핵심 기술·연구 분야
## 주요 제품·서비스
## 회사 현황 (설립·규모·매출)
## 채용·전문연구요원
## 확인하지 못한 것
## 출처 (Sources)                      (notice.SOURCES_HEADING; pages actually read)
```

`Researched` and `research_method` are exported as columns by `results.firm_record`.

### `segmentation.json`

The taxonomy record, plus three pass-through text fields that `validate_segmentation`
keeps:

- `registered_industry`: 사람인's registered 업종 (KSIC name), as evidence.
- `researched_at`: ISO 8601 timestamp in KST.
- `method_version`: `deep-research-v1`.

### `research_log.json`

```json
{
  "firm": "<roster name>",
  "researched_at": "2026-11-14T23:50:12+09:00",
  "completed_at": "2026-11-15T00:05:40+09:00",
  "method_version": "deep-research-v1",
  "model": "claude-opus-5-5",
  "operator": "claude-code-session",
  "roster": {"year": 2026, "업종구분": "중소기업", "소재지": "…"},
  "saramin_card": {"accessed_at": "…", "url": "…", "설립일": "…", "업종": "…",
                   "매출": "…", "평균연봉": "…", "주소": "…", "open_postings": 0},
  "steps": [
    {"action": "search|read|saramin", "query_or_url": "…", "accessed_at": "…",
     "found": "one line, or 'nothing found'"}
  ],
  "disambiguation": "how name and address were matched",
  "gaps": ["what could not be verified"]
}
```

`researched_at` is when research on the firm started and `completed_at` when it
finished. Every timestamp, including each step's `accessed_at`, is written by
[`scripts/deep_research_log.py`](../scripts/deep_research_log.py) from the system
clock in KST. None are typed by hand:

```bash
python3 scripts/deep_research_log.py init    DIR --firm NAME --year 2026 --kind 중소기업 --address ADDR
python3 scripts/deep_research_log.py saramin DIR --url URL --field 설립일=… --field 업종=…
python3 scripts/deep_research_log.py step    DIR --action search --target "query" --found "…"
python3 scripts/deep_research_log.py finish  DIR --disambiguation "…" --gap "…"
python3 scripts/deep_research_log.py run-log firm_results_deep   # rebuild RUN_LOG.md
```

`summary.md`'s `**Researched:**` line and `segmentation.json`'s `researched_at` both
use the `researched_at` that `finish` prints.

A read that returned nothing usable (HTTP 403/404, TLS error, empty or
script-only page) is logged with `--failed`, or with `--found "nothing found …"`.
It is marked `"failed": true`, stays in the log as a record of what was tried,
and is never listed under `## 출처 (Sources)` or counted as a page read. If a
step is reclassified after the fact, it gets a dated `review_note`; its original
`accessed_at` is left unchanged.

## Known limits

- **사람인 coverage.** Small labs and new startups may have no company card, or one
  with no financials. When that happens it is noted under `gaps`.
- **Same-name firms.** The address is the tie-break. A firm with no address match
  gets `low` confidence.
- **Freshness.** A profile is true as of `researched_at`. Postings and news change
  quickly, and nothing in this method refreshes old profiles automatically.
- **Language.** Korean sources dominate. English-only material is read when it is
  the firm's own.
- **Model judgement.** Classification is a model's reading of the sources, written
  as evidence sentences so a person can check it.
