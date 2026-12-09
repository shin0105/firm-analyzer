#!/usr/bin/env python3
"""Assemble a deep-research profile's summary.md (docs/DEEP_RESEARCH.md).

Reads a firm folder's research_log.json, segmentation.json, facts.json and body.md, then
writes summary.md in the layout the viewer and the export already read:
header (with Researched / Method), the AI notice, the 세분류 block, the body,
and a source list built from the pages the log says were actually read. The
folder is then moved under its legacy category, as the pipeline does.

    uv run python scripts/deep_research_render.py firm_results_deep/_pending/<firm> \
        [--webpage https://example.com] [--results firm_results_deep]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

from firm_analyzer.config import load_config
from firm_analyzer.core import segmentation as seg
from firm_analyzer.core.facts import FACTS_FILE, facts_problems
from firm_analyzer.notice import AI_NOTICE_MARKDOWN, SOURCES_HEADING

SOURCE_ACTIONS = ("read", "saramin")
#: High enough that a profile never drops a page it read (a university reads one per lab).
MAX_SOURCES = 40
#: Axes whose confidence may not exceed the log's identity level. `profile` is exempt:
#: size_tier comes from the roster row itself, whoever the firm turns out to be.
IDENTITY_CAPPED_AXES = ("job_industry", "sector", "verticals", "business_model", "value_chain")
CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}
#: Logs started before `init` recorded taxonomy_version (2026-11-15) were all labelled
#: under taxonomy version 2: it was committed at 2026-11-14 23:52 and the first profile
#: was started at 23:55, with no change to taxonomy.yml until version 3.
UNRECORDED_TAXONOMY_VERSION = "2"
#: Methods whose profiles were written before facts.json existed. Theirs is optional.
METHODS_WITHOUT_FACTS = ("deep-research-v1", "deep-research-v2")
#: Sections a profile no longer has (v3).
HIRING_SECTION = "## 채용·전문연구요원"


def header_time(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M KST")


def link_text(url: str) -> str:
    text = url.split("://", 1)[-1].rstrip("/")
    return text if len(text) <= 70 else text[:67] + "…"


def sources(log: dict) -> str:
    seen, lines = set(), []
    card = log.get("saramin_card") or {}
    # A card recorded as not found only names the search that failed.
    urls = [card.get("url")] if card.get("url") and card.get("found") is not False else []
    urls += [
        # A page read through its script or data feed is cited as the page itself.
        step.get("cite") or step["query_or_url"]
        for step in log.get("steps", [])
        if step.get("action") in SOURCE_ACTIONS
        and not step.get("failed")
        and not step.get("withdrawn")  # read once, no longer relied on
        and not str(step.get("found", "")).startswith("nothing found")
    ]
    for url in urls:
        if not str(url).startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        href = url.replace("(", "%28").replace(")", "%29").replace(" ", "%20")
        lines.append(f"- [{link_text(url)}]({href})")
        if len(lines) >= MAX_SOURCES:
            break
    return f"{SOURCES_HEADING}\n\n" + "\n".join(lines) if lines else ""


def identity_problems(segmentation: dict, log: dict) -> list[str]:
    """Axis confidences that claim more than the identity check supports.

    Logs from deep-research-v1 have no identity level and are not checked.
    """
    identity = log.get("identity")
    if identity not in CONFIDENCE_RANK:
        return []
    confidence = segmentation.get("confidence") or {}
    return [
        f"confidence.{axis} is {confidence[axis]} but identity is {identity}"
        for axis in IDENTITY_CAPPED_AXES
        if CONFIDENCE_RANK.get(confidence.get(axis), 0) > CONFIDENCE_RANK[identity]
    ]


def taxonomy_problems(segmentation: dict, log: dict, taxonomy: dict) -> list[str]:
    """Labels that don't follow the current taxonomy, or changed rules without a review.

    segmentation.json must name the taxonomy.yml version its labels follow, and
    that must be the current one. When it is newer than the version the research
    started under, a `review` in the log must record the check.
    """
    current = str(taxonomy.get("version"))
    labelled = segmentation.get("taxonomy_version")
    if labelled != current:
        return [f"segmentation.json taxonomy_version is {labelled or 'missing'} but taxonomy.yml "
                f"is version {current}: check the labels against the version history in "
                "taxonomy.yml, record it with `deep_research_log.py review`, then set taxonomy_version"]
    started = str(log.get("taxonomy_version") or UNRECORDED_TAXONOMY_VERSION)
    reviewed = {str(r.get("taxonomy_version")) for r in log.get("reviews") or []}
    if labelled != started and labelled not in reviewed:
        return [f"labels follow taxonomy v{labelled}, the research started under v{started}, "
                f"and no review in research_log.json records a check against v{labelled}"]
    return []


def record_problems(firm_dir: Path, log: dict, body: str) -> list[str]:
    """A missing or unusable facts.json, or a hiring section in a profile that has none."""
    path = firm_dir / FACTS_FILE
    newer = log["method_version"] not in METHODS_WITHOUT_FACTS
    problems = []
    if path.exists():
        try:
            problems = facts_problems(json.loads(path.read_text(encoding="utf-8")))
        except ValueError as error:
            problems = [f"{FACTS_FILE} is not JSON: {error}"]
    elif newer:
        problems = [f"{FACTS_FILE} is missing (use null for a figure nobody publishes)"]
    if newer and HIRING_SECTION in body:
        problems.append(f"body.md has a '{HIRING_SECTION}' section; {log['method_version']} has none")
    return problems


def last_relabel(log: dict) -> dict | None:
    """The latest review that changed a label, if any."""
    changed = [r for r in log.get("reviews") or [] if r.get("changed")]
    return max(changed, key=lambda r: r["reviewed_at"]) if changed else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dir")
    parser.add_argument("--webpage", default="")
    parser.add_argument(
        "--webpage-confidence", choices=("high", "medium", "low"), default=None,
        help="how sure the homepage URL is the firm's own: low when it was inferred "
             "(e.g. from an e-mail domain) or could not be opened (default: high, "
             "or the value already in webpage.json)",
    )
    parser.add_argument("--results", default="firm_results_deep")
    args = parser.parse_args()

    firm_dir = Path(args.dir)
    log = json.loads((firm_dir / "research_log.json").read_text(encoding="utf-8"))
    raw = json.loads((firm_dir / "segmentation.json").read_text(encoding="utf-8"))
    body = (firm_dir / "body.md").read_text(encoding="utf-8").strip()
    if (firm_dir / "webpage.json").exists():
        # Re-rendering in place keeps the homepage recorded on the first render.
        recorded = json.loads((firm_dir / "webpage.json").read_text(encoding="utf-8"))
        args.webpage = args.webpage or recorded.get("url", "")
        args.webpage_confidence = args.webpage_confidence or recorded.get("confidence")
    args.webpage_confidence = args.webpage_confidence or "high"

    taxonomy = seg.load_taxonomy()
    segmentation = seg.validate_segmentation(raw, taxonomy)
    if segmentation != raw:
        changed = sorted(k for k in set(raw) | set(segmentation) if raw.get(k) != segmentation.get(k))
        sys.exit(f"segmentation.json does not validate unchanged; differing keys: {changed}")
    if not log.get("completed_at"):
        sys.exit("research_log.json has no completed_at; run deep_research_log.py finish first.")
    if segmentation.get("researched_at") != log["researched_at"]:
        sys.exit("segmentation.json researched_at must equal research_log.json researched_at.")
    if segmentation.get("method_version") != log["method_version"]:
        sys.exit(f"segmentation.json method_version must be {log['method_version']} "
                 "(the version research_log.json was started with).")
    capped = identity_problems(segmentation, log)
    if capped:
        sys.exit("confidence exceeds the identity level; lower it or revisit identity: "
                 + "; ".join(capped))
    stale = taxonomy_problems(segmentation, log, taxonomy)
    if stale:
        sys.exit("; ".join(stale))
    unfit = record_problems(firm_dir, log, body)
    if unfit:
        sys.exit("; ".join(unfit))

    categories = load_config().get("categories", [])
    names = {c["id"]: c.get("name", c["id"]) for c in categories}
    category_id = seg.legacy_category(segmentation, taxonomy, set(names) or None)

    header = [
        f"# {log['firm']}",
        "",
        f"**Address:** {log['roster']['소재지']}",
        f"**Category:** {names.get(category_id, category_id)}",
        f"**Researched:** {header_time(log['researched_at'])}",
        f"**Method:** {log['method_version']} (Claude Code, in-session), "
        f"taxonomy v{segmentation['taxonomy_version']}",
    ]
    relabel = last_relabel(log)
    if relabel:
        header.append(f"**Relabelled:** {header_time(relabel['reviewed_at'])} "
                      f"(taxonomy v{relabel['taxonomy_version']})")
    if args.webpage:
        header.append(f"**Official Webpage:** [{args.webpage}]({args.webpage})")

    parts = [
        "\n".join(header),
        AI_NOTICE_MARKDOWN,
        seg.segmentation_markdown(segmentation, taxonomy),
        body,
        sources(log),
    ]
    (firm_dir / "summary.md").write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8")
    if args.webpage:
        (firm_dir / "webpage.json").write_text(
            json.dumps({"url": args.webpage, "confidence": args.webpage_confidence,
                        "source": log["method_version"]},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    target = Path(args.results) / category_id / firm_dir.name
    if firm_dir.resolve() != target.resolve():
        if target.exists():
            sys.exit(f"{target} already exists; remove it or render in place.")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(firm_dir), str(target))
    print(target)


if __name__ == "__main__":
    main()
