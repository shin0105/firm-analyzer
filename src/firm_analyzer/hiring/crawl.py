#!/usr/bin/env python3
"""`firm-hiring`: read the job boards and the firms' careers pages, keep what belongs
to the 인원배정 list, label it.

    firm-hiring crawl                  # both boards and the listed firms' own careers pages
    firm-hiring crawl --source mma     # 병역일터 only
    firm-hiring crawl --source careers # the firms' careers pages only (hiring/careers.py)
    firm-hiring crawl --no-general     # skip 알앤디잡's general R&D listing
    firm-hiring crawl --dry-run        # list and match, write nothing, read no posting page
    firm-hiring stats                  # 직무 and 역량 figures of the stored postings
    firm-hiring relabel                # apply an edited job_roles.yml without reading the boards
    firm-hiring show 빅밸류            # one firm's postings, with their text
    firm-hiring sources                # the sources and when each was last read
    firm-hiring sites                  # the careers page found for each listed firm

What is kept: every posting a board marks as open to 전문연구요원, and any other
posting of a firm on the active list. A posting's own page is read once; later
crawls reuse it unless --refresh-details is given, so a routine refresh costs a
few list pages plus the pages of new postings.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Callable, Iterable, Optional

from firm_analyzer.config import load_config
from firm_analyzer.core import roster
from firm_analyzer.core.roster import firm_key
from firm_analyzer.hiring import careers, roles, store
from firm_analyzer.hiring.match import FirmMatcher, load_aliases
from firm_analyzer.hiring.model import CAREERS, EDUCATIONS, TEXT_FIELDS, Posting
from firm_analyzer.hiring.sources import SourceError, all_sources, source_info
from firm_analyzer.utils.polite_fetch import FetchError, PoliteFetcher

DETAIL_MODES = ("relevant", "none")


def label(posting: Posting, body: str = "") -> None:
    """Give a posting its role, skills and 업무 유형.

    With 담당업무/자격요건/우대사항 found, only those are read: the rest of a posting
    is the firm's introduction and benefits, which name technologies the job does not
    ask for. Without them the whole text is read, and without the page only the title
    and the board's 직무 line. 업무 유형 come from the 담당업무 lines alone.

    The board's 직무 line helps choose the role but is not read for skills once the
    posting's own text is there: 알앤디잡 fills it with an NCS category ("데이터분석,
    임베디드 H/W"), which names a field, not something the posting asks for.
    """
    sections = [line for name in TEXT_FIELDS for line in getattr(posting, name)]
    focus = "\n".join(sections) if sections else body
    posting.role = roles.classify_role(posting.title, posting.field or "", focus)
    posting.skills = roles.extract_skills([posting.title, focus or posting.field or ""])
    posting.tasks = roles.extract_tasks(posting.duties)


def relabel(config: dict) -> dict:
    """Label the stored postings again, after job_roles.yml was edited. Reads no board.

    A posting whose page had no recognisable 담당업무/자격요건/우대사항 was labelled from
    the whole page, which is not kept; those stay as they are and are counted in
    `skipped` (`firm-hiring crawl --refresh-details` reads their pages again).
    """
    stored = store.load_store(config)
    postings = [Posting.from_dict(item) for item in stored["postings"]]
    changed = skipped = 0
    for posting in postings:
        if posting.detailed and not any(getattr(posting, name) for name in TEXT_FIELDS):
            skipped += 1
            continue
        before = (posting.role, posting.skills, posting.tasks, posting.senmun)
        label(posting)
        if posting.source == careers.SOURCE_ID:
            # A board says which postings are for 전문연구요원; on a firm's page it is read
            # from the posting, by a rule that can change like the labels do.
            posting.senmun = careers.marks_senmun(posting)
        changed += before != (posting.role, posting.skills, posting.tasks, posting.senmun)
    stored["postings"] = [posting.to_dict() for posting in postings]
    if postings:
        store.save_store(config, stored)
    return {"postings": len(postings), "changed": changed, "skipped": skipped}


def listed_names(config: dict) -> list[str]:
    """업체명 of every row of the active list; empty when there is no list."""
    index = roster.roster_index(config)
    return [row["업체명"] for row in index.current.values()] if index else []


def sources_for(config: dict, include_general: Optional[bool] = None) -> list:
    """The sources a crawl reads: the boards, then the firms' own careers pages unless
    `hiring.careers` is off."""
    if include_general is None:
        include_general = bool(store.settings(config)["include_general"])
    found = all_sources(include_general)
    if careers.settings(config)["careers"]:
        own_pages = careers.CareersSource.from_config(config)
        if own_pages.sites:  # no firm has a homepage on record: nothing to read
            found.append(own_pages)
    return found


def crawl(
    config: dict,
    sources: Optional[Iterable] = None,
    fetcher: Optional[PoliteFetcher] = None,
    details: str = "relevant",
    refresh_details: bool = False,
    limit: Optional[int] = None,
    dry_run: bool = False,
    progress: Callable[[str], None] = print,
    rediscover: bool = False,
) -> dict:
    """Read the sources and update the store. Returns the store, with a `report` of the run.

    A source may read its posting pages itself while it lists (the careers pages do,
    several sites at a time). It is then told beforehand what is stored and how much
    it may read (`prepare`), `limit` counts its sites rather than its postings, and
    what it learnt about the sites is saved afterwards (`save`).
    """
    if details not in DETAIL_MODES:
        raise ValueError(f"details must be one of {', '.join(DETAIL_MODES)}")
    options = store.settings(config)
    fetcher = fetcher or PoliteFetcher(delay=float(options["delay_seconds"]))
    sources = list(sources) if sources is not None else sources_for(config)
    matcher = FirmMatcher(listed_names(config), load_aliases())
    previous = store.load_postings(config)
    known = {posting.id: posting for posting in previous}
    stored = store.load_store(config)
    now = store.now_kst()

    found: list[Posting] = []
    reached: set[str] = set()
    report = {"sources": {}, "detail_pages": 0, "detail_failures": []}
    for source in sources:
        entry = {"fetched_at": now, "ok": False, "listed": 0, "kept": 0, "error": None}
        report["sources"][source.id] = entry
        own_pace = hasattr(source, "prepare")
        if own_pace:
            source.prepare(known, refresh=refresh_details, read_pages=details == "relevant" and not dry_run,
                           limit=limit, rediscover=rediscover)
        try:
            listed = source.list(fetcher, progress)
        except (FetchError, SourceError) as exc:
            entry["error"] = str(exc)
            progress(f"{source.name}: 목록을 읽지 못했습니다. {exc}")
            continue
        entry["listed"] = len(listed)

        kept = []
        for posting in listed:
            # A careers page comes with the firms it belongs to; a board gives a name to match.
            posting.firms = matcher.match(posting.company) or posting.firms
            if posting.senmun or posting.firms:
                kept.append(posting)
        if limit is not None and not own_pace:
            kept = kept[:limit]
        entry["kept"] = len(kept)
        progress(f"{source.name}: {len(listed)}건 중 {len(kept)}건을 남깁니다 "
                 f"(전문연구요원 {sum(p.senmun for p in kept)}건, 명단 업체 {sum(bool(p.firms) for p in kept)}건).")

        total = len(kept)
        for number, posting in enumerate(kept, start=1):
            old = known.get(posting.id)
            if old is not None and old.detailed and not refresh_details:
                # The page was read before; a posting is not rewritten once it is up.
                for name in (*TEXT_FIELDS, "skills", "tasks", "role", "salary", "headcount", "detailed"):
                    setattr(posting, name, getattr(old, name))
                for name in ("career", "education", "employment", "location", "field", "company"):
                    setattr(posting, name, getattr(old, name) or getattr(posting, name))
                posting.firms = matcher.match(posting.company) or posting.firms
                continue
            body = ""
            if details == "relevant" and not dry_run:
                try:
                    body = source.detail(fetcher, posting)
                    report["detail_pages"] += 1
                    # The page gives the firm's registered name, which may match where the card's did not.
                    posting.firms = matcher.match(posting.company) or posting.firms
                except (FetchError, SourceError) as exc:
                    report["detail_failures"].append({"id": posting.id, "error": str(exc)})
                if not own_pace:
                    progress(f"[{number}/{total}] {source.name}: {posting.company} · {posting.title}")
            label(posting, body)
        found.extend(kept)
        entry["ok"] = True
        reached.add(source.id)
        if own_pace:
            entry["sites"] = source.summary()
            if not dry_run:
                source.save(config)

    postings = store.merge(previous, found, reached, now, int(options["retain_days"]))
    sources_state = {**stored.get("sources", {}), **{
        source_id: entry for source_id, entry in report["sources"].items()
        if entry["ok"] or source_id not in stored.get("sources", {})
    }}
    result = {
        "schema": store.SCHEMA,
        "fetched_at": now if reached else stored.get("fetched_at"),
        "sources": sources_state,
        "postings": [posting.to_dict() for posting in postings],
    }
    report["requests"] = fetcher.requests_made
    report["open"] = sum(posting.open for posting in postings)
    report["closed"] = len(postings) - report["open"]
    if not dry_run:
        report["path"] = str(store.save_store(config, result))
    return {**result, "report": report}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_stats(stats: dict) -> None:
    print(f"열린 공고 {stats['open']}건 (전문연구요원 {stats['senmun']}건), "
          f"명단 업체 {stats['listed_firms']}곳, 마감 후 보관 {stats['closed']}건")
    print(f"\n{'직무':<18}{'공고':>5}{'전문연':>6}{'업체':>5}  많이 요구하는 역량 / 하는 일")
    for role in stats["roles"]:
        skills = ", ".join(f"{skill['name']} {skill['count']}" for skill in role["skills"][:6])
        tasks = ", ".join(f"{task['name']} {task['count']}" for task in role["tasks"][:4])
        print(f"{role['name']:<18}{role['postings']:>5}{role['senmun']:>6}{role['firms']:>5}  {skills}")
        if tasks:
            print(f"{'':<36}업무: {tasks} (담당업무가 있는 {role['with_duties']}건 중)")
    overall = stats["overall"]
    print("\n학력: " + ", ".join(f"{EDUCATIONS.get(key, key)} {count}" for key, count in overall["education"].items()))
    print("경력: " + ", ".join(f"{CAREERS.get(key, key)} {count}" for key, count in overall["career"].items()))


def _print_posting(posting: dict, names: dict) -> None:
    state = "모집 중" if posting.get("open", True) else "마감"
    print(f"\n[{state}] {posting['title']}")
    print(f"  {posting['company']} · {names.get(posting.get('role') or 'other', '')} · "
          f"{posting.get('posted') or '?'} ~ {posting.get('closes') or '상시'}"
          f"{' · 전문연구요원' if posting.get('senmun') else ''}")
    facts = [EDUCATIONS.get(posting.get("education") or "", ""), CAREERS.get(posting.get("career") or "", ""),
             posting.get("salary") or "", posting.get("location") or "", posting.get("headcount") or ""]
    print("  " + " · ".join(fact for fact in facts if fact))
    if posting.get("skills"):
        print("  역량: " + ", ".join(posting["skills"]))
    if posting.get("tasks"):
        print("  업무 유형: " + ", ".join(posting["tasks"]))
    for name, heading in zip(TEXT_FIELDS, ("담당업무", "자격요건", "우대사항")):
        if posting.get(name):
            print(f"  {heading}")
            for line in posting[name]:
                print(f"    - {line}")
    print(f"  {posting['url']}")


def _print_sites(config: dict, missing: bool) -> int:
    sites = careers.load_sites(config)
    if not sites:
        print("No listed firm has a homepage on record (webpage.json in its result folder).", file=sys.stderr)
        return 1
    checked = [site for site in sites if site.checked_at]
    if not checked:
        print("No careers page looked for yet. Run: firm-hiring crawl --source careers", file=sys.stderr)
        return 1
    if missing:
        rows = [site for site in checked if not site.careers_url]
        for site in rows:
            print(f"{site.company:<24} {site.homepage}  {site.error or '채용 링크 없음'}")
        print(f"\n{len(rows)} of {len(checked)} homepages without a careers page.")
        return 0
    rows = [site for site in checked if site.careers_url]
    for site in rows:
        kind = careers.PLATFORMS.get(site.platform or "page", site.platform)
        note = f"공고 {site.postings}건" if site.postings else (site.error or "읽힌 공고 없음")
        print(f"{site.company:<24} {kind:<22} {note:<14} {site.careers_url}")
    print(f"\n{len(rows)} of {len(checked)} homepages have a careers page; "
          f"{sum(site.postings > 0 for site in rows)} with open postings read.")
    return 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Crawl and analyse job postings of the firms on the 인원배정 list")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("crawl", help="Read the sources and update firm_results/_hiring/postings.json")
    run.add_argument("--source", nargs="+", choices=[*(source.id for source in all_sources()), careers.SOURCE_ID],
                     help="Sources to read (default: all)")
    run.add_argument("--no-general", action="store_true",
                     help="Skip 알앤디잡's general R&D listing (keeps only its 전문연구요원 listing)")
    run.add_argument("--details", choices=DETAIL_MODES, default="relevant",
                     help="relevant: read the page of each kept posting once (default). none: list pages only")
    run.add_argument("--refresh-details", action="store_true", help="Read posting pages again even if stored")
    run.add_argument("--limit", type=int, default=None,
                     help="For a trial run: keep at most N postings per board, read at most N firms' careers pages")
    run.add_argument("--rediscover", action="store_true",
                     help="Look for every firm's careers link again instead of trusting the stored one")
    run.add_argument("--delay", type=float, default=None, help="Seconds between requests (default: hiring.delay_seconds)")
    run.add_argument("--dry-run", action="store_true", help="List and match only; read no posting page, write nothing")

    stats = sub.add_parser("stats", help="직무 and 역량 figures of the stored postings")
    stats.add_argument("--json", action="store_true")

    sub.add_parser("relabel", help="Label the stored postings again after editing job_roles.yml (no network)")

    show = sub.add_parser("show", help="The stored postings of one firm, with their text")
    show.add_argument("firm", help="A firm name, or part of one")

    sub.add_parser("sources", help="The sources and when each was last read")

    sites = sub.add_parser("sites", help="The careers page found for each listed firm")
    sites.add_argument("--missing", action="store_true", help="The firms without one instead, and why")

    args = parser.parse_args(argv)
    config = load_config()

    if args.command == "crawl":
        options = store.settings(config)
        include_general = bool(options["include_general"]) and not args.no_general
        chosen = [source for source in sources_for(config, include_general)
                  if not args.source or source.id in args.source]
        if not chosen:
            print("Nothing to read: `hiring.careers` is off in config.yml.", file=sys.stderr)
            return 1
        delay = args.delay if args.delay is not None else float(options["delay_seconds"])
        if not listed_names(config):
            print("Warning: no 인원배정 list in data/, so only 전문연구요원 postings are kept.", file=sys.stderr)
        result = crawl(config, chosen, PoliteFetcher(delay=delay), details=args.details,
                       refresh_details=args.refresh_details, limit=args.limit, dry_run=args.dry_run,
                       rediscover=args.rediscover)
        report = result["report"]
        for entry in report["sources"].values():
            found = entry.get("sites")
            if found:
                kinds = ", ".join(f"{careers.PLATFORMS.get(kind, kind)} {count}"
                                  for kind, count in sorted(found["platforms"].items(), key=lambda item: -item[1]))
                print(f"Careers pages: {found['sites']} firms' homepages, {found['with_careers_page']} with a "
                      f"careers page ({kinds}), {found['with_postings']} with open postings, "
                      f"{found['unreachable']} homepages not readable")
        for failure in report["detail_failures"]:
            print(f"Warning: {failure['id']}: {failure['error']}", file=sys.stderr)
        failed = [source_id for source_id, entry in report["sources"].items() if not entry["ok"]]
        print(f"Summary: {report['open']} open postings, {report['closed']} closed kept, "
              f"{report['detail_pages']} posting pages read, {report['requests']} requests"
              + (f", failed boards: {', '.join(failed)}" if failed else "")
              + (" (dry run, nothing written)" if args.dry_run else ""))
        return 1 if failed and len(failed) == len(report["sources"]) else 0

    if args.command == "relabel":
        result = relabel(config)
        print(f"Summary: {result['postings']} postings, {result['changed']} relabelled"
              + (f", {result['skipped']} left as they were (no sections stored; "
                 "use `firm-hiring crawl --refresh-details`)" if result["skipped"] else ""))
        return 0

    if args.command == "sites":
        return _print_sites(config, args.missing)

    stored = store.load_store(config)
    if not stored["postings"] and args.command != "sources":
        print("No postings stored yet. Run: firm-hiring crawl", file=sys.stderr)
        return 1

    if args.command == "stats":
        figures = store.statistics(stored["postings"])
        if args.json:
            print(json.dumps({"fetched_at": stored["fetched_at"], **figures}, ensure_ascii=False, indent=2))
        else:
            print(f"수집 시각: {stored['fetched_at']}")
            _print_stats(figures)
    elif args.command == "show":
        needle = firm_key(args.firm)
        names = roles.role_names()
        hits = [posting for posting in stored["postings"]
                if needle and (needle in firm_key(posting.get("company", ""))
                               or any(needle in firm_key(name) for name in posting.get("firms") or []))]
        if not hits:
            print(f"No stored posting for '{args.firm}'.")
            return 1
        print(f"{len(hits)}건 (수집 시각 {stored['fetched_at']})")
        for posting in hits:
            _print_posting(posting, names)
    elif args.command == "sources":
        for source in source_info():
            state = stored["sources"].get(source["id"]) or {}
            when = state.get("fetched_at") or "아직 읽지 않음"
            detail = f"{state.get('kept', 0)}건 보관 / {state.get('listed', 0)}건 게시" if state else ""
            print(f"{source['id']:8} {source['name']} ({source['operator']})  {when}  {detail}")
            if source["home"]:
                print(f"{'':8} {source['home']}")
            found = state.get("sites")
            if found:
                print(f"{'':8} 홈페이지 {found['sites']}곳 중 채용 페이지 {found['with_careers_page']}곳, "
                      f"공고가 있는 곳 {found['with_postings']}곳 (firm-hiring sites)")
            if state.get("error"):
                print(f"{'':8} 마지막 오류: {state['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
