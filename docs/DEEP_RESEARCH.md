# Deep research method · `deep-research-v3`

How the "deep research" firm profiles are produced, and how each one records
**when** and **how** it was made. This file is the method's record: any change
to the steps below bumps the version (`deep-research-v4`, …), and every output
names the version it was produced with. What changed between versions, and why,
is under [Version history](#version-history).

> [!WARNING]
> Output is AI-generated from public web sources (see [DISCLAIMER.md](../DISCLAIMER.md)).
> Each profile carries the standard AI notice and lists the sources it was built
> from. It is never committed to this repository: output goes to
> `firm_results_deep/`, which is git-ignored.

## How it differs from the pipeline

| | Pipeline (`firm-summarize`) | `deep-research-v3` |
| --- | --- | --- |
| Who | API model (`config.yml`, e.g. Gemini Flash-Lite) | Claude Code (`claude-opus-5-5`), run interactively in a session |
| Searches | 1 Tavily query, 5 results | 사람인 company card + official site + 2–3 targeted searches |
| Reads pages | No (search snippets only) | Yes: the firm's own site and the pages it cites |
| Identity check | None | Name + roster address + business, recorded as an identity level that caps label confidence; unnamed rows are compared with the previous year's roster |
| Categories | Every axis of `taxonomy.yml`, from five search results | The same axes, from the pages read, with the firm's 사람인 card as evidence |
| Provenance | none | `researched_at`, method version, every query and URL with access time |

## Inputs

- The active 인원배정 list (`data/<year>_전문연구요원_인원배정.csv`): 업체명, 업종구분, 소재지.
- The previous year's list, for the roster comparison in step 2.
- [`taxonomy.yml`](../taxonomy.yml), including the `job_industry` block, a copy of
  사람인's 업종 tree. Its `source` and `captured_at` fields record where and when the
  tree was copied from (https://www.saramin.co.kr/zf_user/jobs/list/industry,
  2026-11-14).

## Tools used

- **Browser** (the Claude desktop app's built-in browser), used by the main session
  only, for 사람인's company search and card: a few requests per batch, limited to
  the firms being researched. No scraper is added to this repository.
- **Research agents.** The main session starts one Claude Code subagent per two
  firms. Each gets this document, the firms' pre-filled `research_log.json` and a
  short brief naming the classification edge case to settle. Agents have no browser.
- **WebSearch**, for finding the official site, news and research topics.
- **WebFetch**, for reading pages. When it is refused or a page renders only through
  scripts, `curl` is used instead, and downloads stay outside the repository.
- **Repository code**, for validation only: `segmentation.validate_segmentation`
  and `results.collect_records`.

## Protocol (per company)

1. **Normalise the name.** Strip the lab suffix (기업부설연구소, 부설연구소, R&D센터,
   기술연구소, 중앙연구소 …) and the legal form ((주), 주식회사) to get the company name.
2. **Roster comparison, when the row names no company** (new in v2). Some rows
   carry only a lab name, e.g. "AI Agent Lab 연구소". For those, run
   `deep_research_log.py roster-diff DIR` before anything else. It logs a
   `roster` step with three lists for the same 소재지: firms that left the roster
   since the previous year, firms that are new, and firms listed there in both
   years. A firm counts as gone or new only if its name, with the legal form
   ignored, is missing from the whole other list, so firms that just moved
   address drop out.
   - If the unnamed row is new, a firm that left the same road that year is a
     candidate parent (the "AI Agent Lab" case).
   - If the unnamed row is in the "both years" list, it was already unnamed last
     year. The other firms on that road in either year are the candidates, e.g.
     a firm whose other lab is listed by name.

   Check every candidate against its own sources (address, business, lab naming)
   and say in the disambiguation why the others were ruled out. A parent found
   only this way gives identity `low`.
3. **사람인 company card.** Search `saramin.co.kr/zf_user/search/company?searchword=<name>`.
   Pick the result whose address matches the roster 소재지. From it, record 설립일,
   대표자, registered 업종, 매출 (with year), 사원수 (with its date) and address.
4. **Official site.** Find the homepage and read its company and product/technology
   pages.
5. **Targeted searches (2–3).** Cover products and technology, recent news (funding,
   IPO, ownership, contracts, insolvency, trading halts) and research areas. Open the
   results that matter instead of relying on snippets. Job postings are not
   researched: a page may be read for what it says about the firm's products or lab,
   never for the opening itself.
6. **Identity.** Decide how sure it is that the sources describe the firm on the
   roster row, and record it with `finish --identity` (required from v2):

   | Level | When |
   | --- | --- |
   | `high` | Name and business agree, and a source places the firm or its lab at the roster 소재지: the 사람인 card, the firm's site, or a job posting. A separate lab office counts if a source names it. |
   | `medium` | Name and business agree across the 사람인 card and the firm's own site, and no same-name firm in the same business turns up, but **no source mentions the roster 소재지**. This is usually an old address or an unlisted lab office. The unseen address goes under `gaps`. |
   | `low` | The row names no company and the parent is inferred (step 2); or a same-name firm in a similar business can't be ruled out; or name, business or address contradict each other. |

   The identity level caps label confidence. `job_industry`, `sector`, `verticals`,
   `business_model` and `value_chain` may not be more confident than identity:
   a profile of the wrong firm is wrong on every axis. `profile` is exempt,
   because its size tier comes from the roster row itself. The render script
   refuses a profile that breaks the cap.
7. **Classify.** Place the firm on every axis in `taxonomy.yml`. For 사람인 업종,
   follow `job_industry_rules`. The label follows what the firm actually sells.
   The registered 업종 is a KSIC name and is often just "연구개발업" for R&D firms,
   so it is recorded as `registered_industry` evidence and never copied in as the label.
   A firm that sells content (books, workbooks, a paper database) uses the
   `content_sales` business model, added in taxonomy version 3. Version 4 added
   models for work billed to an affiliate (`affiliate_service`), agency and
   operated services (`managed_service`), resale (`resale_distribution`) and
   own-brand consumer goods (`own_brand_goods`), six subsectors and a set of
   written tie-breaks. Version 5 added commissioned content production
   (`commissioned_production`), pre-revenue developers (`pre_revenue`) and a
   quantum hardware subsector, and more tie-breaks. Version 6 added IT devices
   and pharmaceutical manufacturing subsectors, rental and leasing
   (`rental_leasing`), and tie-breaks met in the non-AI firms. Version 7
   added a therapy modality and drug delivery vertical, treatment devices
   and animal drugs under existing subsectors, and rules for firms with
   several businesses. Version 8 added the `field` axis, which decides where the
   viewer shows the firm: follow `field_rules`. The full list is in the history at
   the top of `taxonomy.yml`.
8. **Record the figures** in `facts.json` (new in v3): headcount, yearly revenue and
   the dated events a reader should know. See "`facts.json`" below.
9. **Write and validate.** Write the files below. `segmentation.json` must be
   unchanged by `validate_segmentation`, which means every id comes from the taxonomy,
   and its `taxonomy_version` must be the current `version` of `taxonomy.yml`.
10. **Log the run.** `deep_research_log.py finish`, then `run-log` rebuilds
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
    facts.json                     headcount, revenue, dated events
    research_log.json              full provenance
    labs/<lab>.md                  universities only
```

`<legacy_category>` is the group of the firm's `field`, the same rule the pipeline
uses, so the viewer and the export can read the folder. Software firms land in
`ai_ml`, AI or not, so `config.yml` names that folder "AI/Software". So do firms
whose product is AI in another sector, such as medical AI. The sub-field tells
them apart.

### `summary.md`

The header lines are the ones `results.parse_summary_header` reads:

```
# <roster name>

**Address:** <roster 소재지>
**Category:** <legacy category name>
**Researched:** 2026-11-14 23:50 KST
**Method:** deep-research-v3 (Claude Code, in-session), taxonomy v8
**Relabelled:** 2026-11-17 21:29 KST (taxonomy v5)     (only after a review changed a label)
**Official Webpage:** [url](url)

> ⚠️ **AI 생성 콘텐츠** — …            (notice.AI_NOTICE_MARKDOWN)

## 세분류 (Segmentation)               (segmentation.segmentation_markdown)
## 한줄 요약
## 사업 분야
## 핵심 기술·연구 분야
## 주요 제품·서비스
## 회사 현황 (설립·규모·매출)
## 확인하지 못한 것
## 출처 (Sources)                      (notice.SOURCES_HEADING; pages actually read)
```

`Researched`, `Method` and `Relabelled` are exported as the `researched_at`,
`research_method` and `relabelled_at` columns by `results.firm_record`, and the
viewer shows them on the profile.

### `segmentation.json`

The taxonomy record, plus four pass-through text fields that `validate_segmentation`
keeps:

- `registered_industry`: 사람인's registered 업종 (KSIC name), as evidence.
- `researched_at`: ISO 8601 timestamp in KST.
- `method_version`: the version in `research_log.json` (`deep-research-v3` for new
  profiles). The render script refuses a mismatch.
- `taxonomy_version`: the `taxonomy.yml` version the labels follow, as a string
  (`"7"`). The render script refuses anything but the current version, and a
  version newer than the one the research started under unless a review records it
  (see "When the taxonomy changes" below).

### `facts.json`

The figures the viewer filters by, checked by `core/facts.py`:

```json
{
  "employees": {"count": 162, "as_of": "2026-09"},
  "revenue": {"eok": 131.0, "year": 2025},
  "alerts": [{"kind": "trading_halt", "date": "2025-08", "text": "…", "url": "https://…"}]
}
```

- `employees`: the latest headcount a source states, with its month. 사람인's 국민연금
  figure comes first. A band such as "51~300명" is not a headcount.
- `revenue`: the latest full year, in 억원 (100 million won). Use the consolidated
  figure when the firm reports one, and say so in `body.md`. Never a forecast, and
  never an aggregator's figure that no filing or report confirms.
- `alerts`: only `bankruptcy` (파산 선고), `rehabilitation` (회생절차) and `trading_halt`
  (주식 거래정지) that still stand, each with its date, one sentence and a source a reader
  can open. Losses or 자본잠식 stay in the prose.
- A figure nobody publishes is `null`. It is never estimated.

### `research_log.json`

```json
{
  "firm": "<roster name>",
  "researched_at": "2026-11-14T23:50:12+09:00",
  "completed_at": "2026-11-15T00:05:40+09:00",
  "method_version": "deep-research-v3",
  "taxonomy_version": "8",
  "model": "claude-opus-5-5",
  "operator": "claude-code-session",
  "roster": {"year": 2026, "업종구분": "중소기업", "소재지": "…"},
  "saramin_card": {"accessed_at": "…", "url": "…", "설립일": "…", "업종": "…",
                   "매출": "…", "사원수": "…", "주소": "…"},
  "steps": [
    {"action": "search|read|saramin|note|roster", "query_or_url": "…", "accessed_at": "…",
     "found": "one line, or 'nothing found'"},
    {"action": "read", "query_or_url": "https://…/_nuxt/D5tX.js", "cite": "https://…/about",
     "accessed_at": "…", "found": "…"}
  ],
  "identity": "high|medium|low",
  "disambiguation": "how name and address were matched",
  "gaps": ["what could not be verified"],
  "reviews": [
    {"reviewed_at": "…", "operator": "claude-code-session", "taxonomy_version": "8",
     "changed": ["business_model"], "note": "what was checked and why"}
  ]
}
```

`identity` is absent from v1 logs. `taxonomy_version` is absent from the 61 logs
started before taxonomy version 3 (the last at 2026-11-15 18:02 KST); all of them
were labelled under taxonomy version 2.
`reviews` appears only once a finished profile has been checked again.

`researched_at` is when research on the firm started and `completed_at` when it
finished. Every timestamp, including each step's `accessed_at`, is written by
[`scripts/deep_research_log.py`](../scripts/deep_research_log.py) from the system
clock in KST. None are typed by hand:

```bash
python3 scripts/deep_research_log.py init    DIR --firm NAME --year 2026 --kind 중소기업 --address ADDR
uv run python scripts/deep_research_log.py roster-diff DIR      # unnamed rows only (step 2)
python3 scripts/deep_research_log.py saramin DIR --url URL --field 설립일=… --field 업종=…
python3 scripts/deep_research_log.py step    DIR --action search --target "query" --found "…"
python3 scripts/deep_research_log.py step    DIR --action read --target SCRIPT_URL --cite PAGE_URL --found "…"
python3 scripts/deep_research_log.py finish  DIR --identity medium --disambiguation "…" --gap "…"
python3 scripts/deep_research_log.py review  DIR --taxonomy-version 8 [--changed business_model]... --note "…"
python3 scripts/deep_research_log.py withdraw DIR --match URL_PART --reason "…"
python3 scripts/deep_research_log.py run-log firm_results_deep   # rebuild RUN_LOG.md
uv run python scripts/deep_research_render.py DIR --webpage URL [--webpage-confidence low]
```

`roster-diff` runs under `uv run` because it reads the rosters with the repository's
roster module. The other log commands need only the standard library.

`summary.md`'s `**Researched:**` line and `segmentation.json`'s `researched_at` both
use the `researched_at` that `finish` prints.

A read that returned nothing usable (HTTP 403/404, TLS error, empty or
script-only page) is logged with `--failed`, or with `--found "nothing found …"`.
It is marked `"failed": true`, stays in the log as a record of what was tried,
and is never listed under `## 출처 (Sources)` or counted as a page read. If a
step is reclassified after the fact, it gets a dated `review_note`; its original
`accessed_at` is left unchanged.

A page that was read but must no longer be used, e.g. one its site's robots.txt
closes to automated clients, is marked with `withdraw`. The step keeps its time and
finding, since the page was read, and gains `"withdrawn": {"at", "reason"}`. It is
no longer listed as a source or counted as a page read. Every fact that rested on it
is confirmed from another page or removed from the profile, and a `review` says which.
DART report pages (`/dsaf001/main.do`, `/report/viewer.do`) are such pages. For a
listed firm, the same filing can be read on KIND (`kind.krx.co.kr`).

Some sites render only through scripts, so their text has to be read from a
script file or data feed (new in v2). Log that file's URL as `--target`, which
records exactly what was read, and the page a reader would open as `--cite`. The
source list shows the `cite` URL. Script files often carry build hashes, e.g.
`_nuxt/D5tXpIPF.js`, and stop resolving at the site's next deploy.

The official homepage in the header is recorded in `webpage.json` with a
confidence. Use `--webpage-confidence low` when the URL was inferred, e.g. from
an e-mail domain, or could not be opened.

### When the taxonomy changes

`taxonomy.yml` has its own `version` and a dated history at its top. A change to
an id or a rule bumps it. The research protocol is unchanged, so the method
version stays the same.

After a bump, every finished profile is checked against the changes before it is
rendered again; the render script enforces this. The research is not redone. For
each profile:

1. Read its labels and evidence against the new rules.
2. Edit `segmentation.json` where a label changes, with evidence from pages the log
   already lists, and set `taxonomy_version` to the new version.
3. Run `review --taxonomy-version N`, with `--changed` naming each edited key, or
   no `--changed` when every label stood, and a note on what was checked.
4. Render again. A review that changed a label adds the `**Relabelled:**` header
   line, and RUN_LOG.md shows its time in the `relabelled` column.

`researched_at` never moves: a relabelled profile is still only as fresh as its
research.

## Known limits

- **사람인 coverage.** Small labs and new startups may have no company card, or one
  with no financials. When that happens it is noted under `gaps`.
- **Same-name firms.** The address is the tie-break. When name and business agree
  but no source shows the roster address, identity is `medium`. It is `low` when a
  same-name firm can't be ruled out (step 6).
- **Unnamed roster rows.** The roster comparison only finds a parent that was on
  last year's list at the same 소재지. A firm that is new to the roster, or that
  moved and renamed its lab in the same year, won't show up.
- **Freshness.** A profile is true as of `researched_at`. News changes
  quickly, and nothing in this method refreshes old profiles automatically.
- **Language.** Korean sources dominate. English-only material is read when it is
  the firm's own.
- **Model judgement.** Classification is a model's reading of the sources, written
  as evidence sentences so a person can check it.

## Version history

### `deep-research-v3` (2026-12-09)

The profiles are about which firms are on the 인원배정 list and what they do. A posting
goes stale within weeks, so hiring is no longer researched:

| Change | Why |
| --- | --- |
| No hiring search, no `채용·전문연구요원` section, no postings count from the 사람인 card | The list decides who is designated, and [병역일터](https://work.mma.go.kr) shows it live. The viewer links each firm there instead. |
| Step 8: `facts.json`, required by the render script | Headcount, revenue and insolvency or trading halts were in the prose only, so the viewer could not filter by them. |
| Queues match firms by `roster.firm_key`, not by exact name | 34 listed firms were in no queue, because the list and the old result folders space the lab suffix differently. |

Profiles made under v1 and v2 are not re-run. Their `facts.json` was filled in from
their own text and 사람인 figures on 2026-12-09, with 4 alerts. Their hiring section
stays in the record and is left out of the published edition
(`web/public_edition.py`).

### `deep-research-v2` (2026-11-15)

During the pilot, three rules were applied case by case. v2 makes them written
steps:

| Change | Prompted by |
| --- | --- |
| Step 2: compare with the previous year's roster when a row names no company, using `roster-diff` | Batch 3. "AI Agent Lab 연구소" had no company name, and a manual comparison with the 2025 roster pointed to (주)이스트소프트. |
| Step 6: record an identity level with `finish --identity`; it caps label confidence. Identity is `medium` when only the roster address is unconfirmed | Batch 4. Four of 10 roster addresses appeared in no source, though name, business and 사람인 card agreed. v1 said `low` on any mismatch; the agents used `medium`. |
| `step --cite` for pages read through their scripts | Batch 5. 텔레칩스's source list linked to a hashed script file. |

Before any v2 profile was made, `roster-diff` gained its "here in both years"
list. Its first real use was an unnamed row that was already unnamed in 2025, and
the gone/new lists alone didn't show the other firms on that road.

The render script now also refuses a `segmentation.json` whose `method_version`
differs from the log's. The Tools section now describes how the batches were
actually run: research agents with WebSearch and WebFetch, and the browser only
for 사람인.

Profiles made under v1 are not re-run. They keep `deep-research-v1` in their logs
and headers and have no `identity` field: RUN_LOG.md shows "–", and re-rendering
does not apply the identity check.

Taxonomy version 3 (2026-11-15, after batch 6) changed the classification rules,
not the protocol, so the method stays v2. It also changed how labels are recorded:
`taxonomy_version` in `segmentation.json` and in new logs, the `review` command,
and the `Relabelled` header line. All 61 profiles made before it were reviewed
against version 3 (see "When the taxonomy changes").

Taxonomy version 4 (2026-11-16, after batch 20) closed the 32 gaps recorded in
batches 7–19, again without changing the protocol. It added six subsectors
(consumer internet, chip design services and EDA, life-science research tools,
shipbuilding and marine, power generation and nuclear, mobility services), four
business models, a geospatial and space vertical, and written tie-breaks for
cases the agents had decided one by one: vehicle autonomy, CCTV video software,
quantum, embedded and index licences, test and meter equipment, and SW/AI
verification services. All 201 records were reviewed against it.

Taxonomy version 5 (2026-11-17, after the random queue's last batch, 26) closed
the 14 gaps recorded in batches 21–26, again without changing the protocol. It
added a quantum hardware subsector, two business models (commissioned content
production, pre-revenue developers), printing under publishing, usage-based
fees under B2B SaaS, and tie-breaks for training equipment, robot integrators,
face recognition and access control, survey and map contracts, diagnosis
systems that bundle sensors and AI, vehicle sensors, panel-mounted power
meters, robots versus other production equipment, and regulatory consulting.
Some `job_industry` rules now cite 사람인's third level (소분류), such as
토지·측량 under 건설·건축·토목·시공. All 264 records were reviewed against it.

Taxonomy version 6 (2026-11-18, after non-AI batches 27–30) closed the 17 gaps
those batches recorded, again without changing the protocol. The non-AI firms
span more industries than the AI·SW firms, so they found gaps faster. Version 6
added:

- two subsectors: IT devices, with the sector renamed 반도체·전자부품·IT기기,
  and pharmaceutical manufacturing;
- a rental and leasing business model, own-brand drugs under
  `own_brand_goods`, and a MEMS and microfluidics vertical;
- tie-breaks for licence-plus-maintenance software, devices sold with their
  own consumables, central-lab diagnostic tests, clinical versus research
  devices, modular buildings, co-run consumer platforms, e-book and webtoon
  stores, and learning apps;
- 사람인 rules for health food, defence parts, engineering consultancies and
  firms that sell both data and news.

All 304 records were reviewed against it.

Taxonomy version 7 (2026-12-05, after non-AI batches 31–33) closed the 17 gaps
those batches recorded, again without changing the protocol. Version 7 added:

- a therapy modality and drug delivery vertical (`therapeutic_modality`) for
  antibody, gene, cell, RNA, exosome and microbiome platforms and for
  delivery devices; microneedles moved there from the MEMS vertical;
- treatment devices and dental materials under `diagnostics_device`, renamed
  진단·치료 의료기기; animal drugs under pharmaceutical manufacturing; HVAC
  and refrigeration equipment under industrial machinery;
- tie-breaks for EMR and other hospital software, assessment systems sold to
  schools, government-funded job training, AI ad products and medical food;
- rules for same-brand sister firms, firms with several businesses and no
  published split, and changes during the current year;
- 사람인 rules for solar and other renewable equipment, building-services
  consultancies, architecture firms with supervision licences, defence gear
  also sold to civil buyers, and job training.

All 334 records were reviewed against it.

Taxonomy version 8 (2026-12-08) added one axis, `field`, again without changing
the protocol. It decides where the viewer shows a firm. The four broad areas stay,
each with sub-fields, and a firm whose product is AI sits under AI whatever its
sector. No other label changed. All 364 records got a field, and 63 moved to
another folder with it: 34 from healthcare and 27 from general to `ai_ml`, and 2
from general to finance.

The same day, random samples of finished profiles (18 firms, 108 claims) were
checked against their sources: 99 claims held, 2 were wrong, 4 had no support in
the cited page and 3 pages could not be reached. The wrong and unsupported claims
were corrected, along with about 25 other profiles that were thin or out of date.

### `deep-research-v1` (2026-11-14)

The first version, used for pilot batches 1–5 (2026-11-14 23:55 to 2026-11-15
14:52 KST): 50 companies and one graduate school with 16 labs. Three fixes landed
during v1 without a version bump. Each changes how a result is recorded, not how
the research is done:

- Failed page reads are kept out of source lists (after batch 1).
- A 사람인 card recorded as not found is not listed as a source (batch 2).
- `--webpage-confidence` records an inferred homepage as uncertain (batch 4).
