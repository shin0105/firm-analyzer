#!/usr/bin/env python3
"""Provenance log for deep-research profiles (docs/DEEP_RESEARCH.md).

Every timestamp in research_log.json comes from this script reading the system
clock in KST, so no date in a profile is ever typed by hand. Standard library
only, except `roster-diff`, which reads the rosters with the repository's roster
module and so runs under `uv run`.

    deep_research_log.py now
    deep_research_log.py init DIR --firm NAME --year 2026 --kind 중소기업 --address ADDR
    deep_research_log.py roster-diff DIR [--data data]   # firms that left/joined at this address
    deep_research_log.py step DIR --action search --target "query or url" --found "..."
    deep_research_log.py step DIR --action read --target SCRIPT_URL --cite PAGE_URL --found "..."
    deep_research_log.py saramin DIR --url URL --field 설립일=2018-02-23 --field 업종=...
    deep_research_log.py finish DIR --identity medium --disambiguation "..." [--gap "..."]...
    deep_research_log.py review DIR --taxonomy-version 3 [--changed business_model]... --note "..."
    deep_research_log.py withdraw DIR --match URL_PART --reason "..."   # stop using pages that were read
    deep_research_log.py run-log RESULTS_DIR   # rebuild RUN_LOG.md from every log
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

METHOD_VERSION = "deep-research-v2"
MODEL = "claude-opus-5-5"
OPERATOR = "claude-code-session"
LOG_NAME = "research_log.json"
KST = timezone(timedelta(hours=9), "KST")
ACTIONS = ("search", "read", "saramin", "note", "roster")
#: How sure we are that the sources describe the firm on the roster row (DEEP_RESEARCH.md).
IDENTITY_LEVELS = ("high", "medium", "low")
#: Names listed per side in a roster-diff step before the rest are only counted.
ROSTER_DIFF_NAMES = 15
TAXONOMY_FILE = Path(__file__).resolve().parent.parent / "taxonomy.yml"
#: segmentation.json keys a review can record as changed.
REVIEW_AXES = ("field", "job_industry", "sector", "subsector", "verticals", "business_model",
               "value_chain", "profile")


def taxonomy_version() -> str:
    """The top-level `version:` of taxonomy.yml, read without a YAML parser."""
    text = TAXONOMY_FILE.read_text(encoding="utf-8")
    match = re.search(r"^version:\s*['\"]?(\w+)", text, re.M)
    if not match:
        sys.exit(f"{TAXONOMY_FILE} has no top-level version.")
    return match.group(1)


def now() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def header_time(iso: str) -> str:
    """`2026-11-14T23:50:12+09:00` -> `2026-11-14 23:50 KST` for summary.md."""
    return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M KST")


def load(directory: Path) -> dict:
    path = directory / LOG_NAME
    if not path.exists():
        sys.exit(f"{path} not found; run `init` first.")
    return json.loads(path.read_text(encoding="utf-8"))


def save(directory: Path, log: dict) -> None:
    (directory / LOG_NAME).write_text(
        json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def cmd_init(args) -> None:
    directory = Path(args.dir)
    directory.mkdir(parents=True, exist_ok=True)
    if (directory / LOG_NAME).exists() and not args.force:
        sys.exit(f"{directory / LOG_NAME} exists; pass --force to start over.")
    started = now()
    save(directory, {
        "firm": args.firm,
        "researched_at": started,
        "completed_at": None,
        "method_version": METHOD_VERSION,
        # The rules the labels will follow; a later relabel is a `review`.
        "taxonomy_version": taxonomy_version(),
        "model": MODEL,
        "operator": OPERATOR,
        "roster": {"year": args.year, "업종구분": args.kind, "소재지": args.address},
        "saramin_card": None,
        "steps": [],
        "disambiguation": None,
        "gaps": [],
    })
    print(started)


def cmd_step(args) -> None:
    directory = Path(args.dir)
    log = load(directory)
    stamp = now()
    step = {
        "action": args.action,
        "query_or_url": args.target,
        "accessed_at": stamp,
        "found": args.found or "nothing found",
    }
    if args.cite:
        # The page a reader should open when the text came from its script or data feed.
        if not args.cite.startswith(("http://", "https://")):
            sys.exit("--cite must be an http(s) URL.")
        step["cite"] = args.cite
    if args.failed or is_failed(step):
        step["failed"] = True
    log["steps"].append(step)
    save(directory, log)
    print(stamp)


def is_failed(step: dict) -> bool:
    """A read that returned no usable content (error, block, empty page).

    Failed reads stay in the log, since they show what was tried, but they are
    never listed as a source in summary.md.
    """
    return bool(step.get("failed")) or str(step.get("found", "")).startswith("nothing found")


def is_source(step: dict) -> bool:
    """A page that was read, gave usable content and is still relied on."""
    return (step.get("action") in ("read", "saramin")
            and not is_failed(step) and not step.get("withdrawn"))


def cmd_withdraw(args) -> None:
    """Stop using pages that were read, e.g. because the site closes them to automated clients.

    The steps stay in the log with their original time and finding, because the
    pages were in fact read; they are only no longer listed or counted as sources.
    """
    directory = Path(args.dir)
    log = load(directory)
    stamp = now()
    matched = [s for s in log["steps"] if is_source(s)
               and any(m in s["query_or_url"] or m in s.get("cite", "") for m in args.match)]
    if not matched:
        sys.exit(f"no source in {directory / LOG_NAME} matches {args.match}.")
    for step in matched:
        step["withdrawn"] = {"at": stamp, "reason": args.reason}
    save(directory, log)
    print(f"{stamp} withdrew {len(matched)}")


def cmd_saramin(args) -> None:
    directory = Path(args.dir)
    log = load(directory)
    card = {"accessed_at": now(), "url": args.url}
    for item in args.field or []:
        key, _, value = item.partition("=")
        card[key.strip()] = value.strip()
    if args.not_found:
        card["found"] = False
    log["saramin_card"] = card
    save(directory, log)
    print(card["accessed_at"])


def cmd_finish(args) -> None:
    directory = Path(args.dir)
    log = load(directory)
    log["completed_at"] = now()
    log["identity"] = args.identity
    log["disambiguation"] = args.disambiguation
    log["gaps"] = list(args.gap or [])
    save(directory, log)
    print(json.dumps({
        "researched_at": log["researched_at"],
        "header_researched": header_time(log["researched_at"]),
        "method_version": log["method_version"],
        "identity": log["identity"],
        "steps": len(log["steps"]),
    }, ensure_ascii=False))


def cmd_review(args) -> None:
    """Record a later check of a finished profile's labels, e.g. against a new taxonomy.

    The research itself is not redone: the note says what was checked, and
    `changed` lists the segmentation.json keys that were edited (empty when the
    labels stood).
    """
    directory = Path(args.dir)
    log = load(directory)
    if not log.get("completed_at"):
        sys.exit("this research is not finished; review a profile after `finish`.")
    stamp = now()
    log.setdefault("reviews", []).append({
        "reviewed_at": stamp,
        "operator": OPERATOR,
        "taxonomy_version": args.taxonomy_version,
        "changed": list(dict.fromkeys(args.changed or [])),
        "note": args.note,
    })
    save(directory, log)
    print(stamp)


def last_relabel(log: dict) -> dict | None:
    """The latest review that changed a label, if any."""
    changed = [r for r in log.get("reviews") or [] if r.get("changed")]
    return max(changed, key=lambda r: r["reviewed_at"]) if changed else None


def roster_neighbours(previous, current, address: str) -> tuple[list, list, list]:
    """Rows at `address`: gone since `previous`, new in `current`, and listed there in both.

    A firm counts as gone or new only if its name (legal form ignored) is
    absent from the whole other roster, so a firm that merely moved address
    is not reported. "Both" catches an unnamed row that was already on last
    year's list, where gone/new alone show nothing. Both frames are
    normalised rosters.
    """
    from firm_analyzer.core.roster import firm_key

    previous_keys = set(previous["업체명"].map(firm_key))
    current_keys = set(current["업체명"].map(firm_key))
    previous_here = set(previous.loc[previous["소재지"] == address, "업체명"].map(firm_key))

    def rows(frame, keep):
        here = frame[frame["소재지"] == address]
        return [
            {"업종구분": row.get("업종구분", ""), "업체명": row["업체명"], "소재지": row["소재지"]}
            for row in here.to_dict(orient="records")
            if keep(firm_key(row["업체명"]))
        ]

    return (
        rows(previous, lambda key: key not in current_keys),
        rows(current, lambda key: key not in previous_keys),
        rows(current, lambda key: key in previous_here),
    )


def roster_diff_summary(gone: list, new: list, previous_year: int, year: int,
                        stayed: list = ()) -> str:
    if not gone and not new and not stayed:
        return f"no firm listed at this address in {previous_year} or {year}"

    def names(rows):
        listed = "; ".join(f"{r['업체명']} [{r['업종구분']}]" for r in rows[:ROSTER_DIFF_NAMES])
        extra = len(rows) - ROSTER_DIFF_NAMES
        return (listed + (f"; … +{extra} more" if extra > 0 else "")) or "none"

    return (f"gone since {previous_year}: {names(gone)} | new in {year}: {names(new)}"
            f" | here in both years: {names(list(stayed))}")


def cmd_roster_diff(args) -> None:
    from firm_analyzer.core import roster  # repository code: run with `uv run`

    directory = Path(args.dir)
    log = load(directory)
    year = int(log["roster"]["year"])
    address = " ".join(str(log["roster"]["소재지"]).split())
    paths = {y: Path(args.data) / roster.roster_filename(y) for y in (year - 1, year)}
    missing = [str(p) for p in paths.values() if not p.exists()]
    if missing:
        sys.exit(f"roster not found: {', '.join(missing)}")
    previous, current = (roster.normalize_roster(roster.read_roster(paths[y])) for y in (year - 1, year))
    gone, new, stayed = roster_neighbours(previous, current, address)

    stamp = now()
    log["steps"].append({
        "action": "roster",
        "query_or_url": f"{paths[year - 1].as_posix()} -> {paths[year].as_posix()} @ {address}",
        "accessed_at": stamp,
        "found": roster_diff_summary(gone, new, year - 1, year, stayed),
    })
    save(directory, log)
    print(json.dumps({"accessed_at": stamp, "address": address,
                      f"gone_since_{year - 1}": gone, f"new_in_{year}": new,
                      "here_in_both_years": stayed},
                     ensure_ascii=False, indent=1))


def cmd_run_log(args) -> None:
    root = Path(args.results_dir)
    rows = []
    for path in sorted(root.rglob(LOG_NAME)):
        log = json.loads(path.read_text(encoding="utf-8"))
        reads = sum(1 for s in log.get("steps", []) if is_source(s))
        searches = sum(1 for s in log.get("steps", []) if s.get("action") == "search")
        outcome = "complete" if log.get("completed_at") else "incomplete"
        rows.append((
            log.get("researched_at") or "",
            log.get("completed_at") or "",
            log.get("firm") or path.parent.name,
            log.get("method_version") or "",
            log.get("identity") or "–",  # v1 logs predate the identity level
            (last_relabel(log) or {}).get("reviewed_at") or "–",
            searches,
            reads,
            len(log.get("gaps") or []),
            outcome,
            path.parent.relative_to(root).as_posix(),
        ))
    rows.sort()
    lines = [
        "# Deep research run log",
        "",
        f"Rebuilt {now()} from every `{LOG_NAME}` under this folder. "
        "Method: docs/DEEP_RESEARCH.md.",
        "",
        "| researched_at | completed_at | firm | method | identity | relabelled | searches | pages read (usable) | gaps | outcome | folder |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    (root / "RUN_LOG.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(rows)} entries -> {root / 'RUN_LOG.md'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("now").set_defaults(func=lambda _: print(now()))

    p = sub.add_parser("init")
    p.add_argument("dir")
    p.add_argument("--firm", required=True)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--kind", required=True, help="roster 업종구분")
    p.add_argument("--address", required=True, help="roster 소재지")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("step")
    p.add_argument("dir")
    p.add_argument("--action", choices=ACTIONS, required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--found", default="")
    p.add_argument("--failed", action="store_true",
                   help="the page returned no usable content (error, block, empty)")
    p.add_argument("--cite", default="",
                   help="page URL to list as the source when --target is the script or "
                        "data feed the page's text was read from")
    p.set_defaults(func=cmd_step)

    p = sub.add_parser("roster-diff")
    p.add_argument("dir")
    p.add_argument("--data", default="data", help="folder with <year>_전문연구요원_인원배정.csv")
    p.set_defaults(func=cmd_roster_diff)

    p = sub.add_parser("saramin")
    p.add_argument("dir")
    p.add_argument("--url", required=True)
    p.add_argument("--field", action="append", help="key=value from the 사람인 card")
    p.add_argument("--not-found", action="store_true")
    p.set_defaults(func=cmd_saramin)

    p = sub.add_parser("finish")
    p.add_argument("dir")
    p.add_argument("--identity", choices=IDENTITY_LEVELS, required=True,
                   help="how sure the sources describe the roster row's firm")
    p.add_argument("--disambiguation", required=True)
    p.add_argument("--gap", action="append")
    p.set_defaults(func=cmd_finish)

    p = sub.add_parser("review")
    p.add_argument("dir")
    p.add_argument("--taxonomy-version", required=True,
                   help="the taxonomy.yml version the labels were checked against")
    p.add_argument("--changed", action="append", choices=REVIEW_AXES,
                   help="a segmentation.json key that was edited (repeat; omit if none)")
    p.add_argument("--note", required=True, help="what was checked and why")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("withdraw")
    p.add_argument("dir")
    p.add_argument("--match", action="append", required=True,
                   help="part of the read page's URL or cite URL (repeat for several)")
    p.add_argument("--reason", required=True, help="why the pages are no longer used")
    p.set_defaults(func=cmd_withdraw)

    p = sub.add_parser("run-log")
    p.add_argument("results_dir")
    p.set_defaults(func=cmd_run_log)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
