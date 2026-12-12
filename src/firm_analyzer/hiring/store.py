"""Where crawled postings are kept, and what of them is shown.

    <output.directory>/_hiring/postings.json

    {"schema": 1,
     "fetched_at": "2026-12-12T14:03:11+09:00",        # the last crawl that reached a board
     "sources": {"mma": {"fetched_at": "…", "ok": true, "listed": 51, "kept": 51, "error": null}},
     "postings": [Posting, …]}

The folder is inside the git-ignored results directory because a posting's
sentences (담당업무, 자격요건, 우대사항) are scraped third-party text, like
raw_search.json. `public_posting` is the edition without them: the facts of the
posting, the labels this project gave it, and the link to the original.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from firm_analyzer.config import results_dir
from firm_analyzer.core.roster import firm_key
from firm_analyzer.hiring import roles
from firm_analyzer.hiring.model import TEXT_FIELDS, Posting

SCHEMA = 1
HIRING_DIR = "_hiring"
POSTINGS_FILE = "postings.json"
KST = ZoneInfo("Asia/Seoul")
DEFAULTS = {
    # Seconds between two requests to the same board.
    "delay_seconds": 1.5,
    # Also read 알앤디잡's general R&D listing; only postings of listed firms are kept.
    "include_general": True,
    # Days a posting stays after it left its board, as the firm's recent hiring history.
    "retain_days": 180,
    # Publish the posting's own 담당업무/자격요건/우대사항 lines on the static site.
    # Off: the site shows facts, labels and the link, and the text stays on this machine.
    "public_excerpts": False,
}
TOP_SKILLS = 12


def settings(config: Optional[dict]) -> dict:
    """The `hiring` section of config.yml over the defaults."""
    return {**DEFAULTS, **((config or {}).get("hiring") or {})}


def now_kst() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def hiring_dir(config: dict) -> Path:
    return results_dir(config) / HIRING_DIR


def empty_store() -> dict:
    return {"schema": SCHEMA, "fetched_at": None, "sources": {}, "postings": []}


def load_store(config: dict) -> dict:
    """The stored crawl; an empty one when nothing was crawled yet or the file is unreadable."""
    path = hiring_dir(config) / POSTINGS_FILE
    try:
        with open(path, "r", encoding="utf-8") as handle:
            store = json.load(handle)
    except (OSError, ValueError):
        return empty_store()
    if not isinstance(store, dict) or not isinstance(store.get("postings"), list):
        return empty_store()
    store.setdefault("sources", {})
    store.setdefault("fetched_at", None)
    return store


def save_store(config: dict, store: dict) -> Path:
    """Write the store through a temporary file, so a reader never sees half of it."""
    directory = hiring_dir(config)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / POSTINGS_FILE
    temporary = path.with_suffix(".json.tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(store, handle, ensure_ascii=False, indent=1)
    os.replace(temporary, path)
    return path


def load_postings(config: dict) -> list[Posting]:
    return [Posting.from_dict(item) for item in load_store(config)["postings"] if isinstance(item, dict)]


def merge(previous: Iterable[Posting], found: Iterable[Posting], reached: set, now: str,
          retain_days: int = DEFAULTS["retain_days"]) -> list[Posting]:
    """This crawl's postings joined with the stored ones.

    - A posting seen again keeps the time it was first seen.
    - A posting its board no longer lists is kept as closed for `retain_days`.
    - A board that could not be reached (`reached` lacks it) changes nothing of its own:
      its stored postings stay as they were, so one bad day does not close them all.
    """
    current = {posting.id: posting for posting in found}
    before = {posting.id: posting for posting in previous}
    cutoff = (datetime.fromisoformat(now) - timedelta(days=retain_days)).isoformat(timespec="seconds")

    merged = []
    for posting in current.values():
        old = before.get(posting.id)
        posting.first_seen = (old.first_seen if old else None) or now
        posting.last_seen = now
        posting.open = True
        merged.append(posting)
    for posting in before.values():
        if posting.id in current:
            continue
        if posting.source in reached:
            posting.open = False
            if (posting.last_seen or now) < cutoff:
                continue
        merged.append(posting)
    # Open before closed, newest first within each; the sorts are stable.
    merged.sort(key=lambda posting: posting.id)
    merged.sort(key=lambda posting: posting.posted or "", reverse=True)
    merged.sort(key=lambda posting: not posting.open)
    return merged


# ---------------------------------------------------------------------------
# What is shown
# ---------------------------------------------------------------------------

def public_posting(posting: dict, excerpts: bool = False) -> dict:
    """A posting without its own sentences, unless `excerpts` asks for them."""
    if excerpts:
        return dict(posting)
    return {key: value for key, value in posting.items() if key not in TEXT_FIELDS}


def by_firm(postings: Iterable[dict]) -> dict[str, list[dict]]:
    """Postings under the `firm_key` of each listed firm they belong to."""
    index: dict[str, list[dict]] = {}
    for posting in postings:
        for name in posting.get("firms") or []:
            index.setdefault(firm_key(name), []).append(posting)
    return index


def _counts(values: Iterable[Optional[str]]) -> dict[str, int]:
    return dict(Counter(value for value in values if value).most_common())


def statistics(postings: list[dict]) -> dict:
    """직무 and 역량 figures over the postings that are open now.

    `roles` counts postings and firms per role and says what those postings ask for
    and do: the skills named most often (역량), the kinds of work in their 담당업무
    (업무 유형), and the split by degree and experience. Skills are counted over the
    postings whose own page was read (`detailed`), tasks over those whose 담당업무 was
    found (`with_duties`). A firm is the posting's `company` as written, so two
    spellings count twice. `overall` is the same profile over every open posting.
    """
    names = roles.role_names()
    groups = roles.skill_groups()
    opened = [posting for posting in postings if posting.get("open", True)]

    def profile(rows: list[dict]) -> dict:
        detailed = [row for row in rows if row.get("detailed")]
        skills = Counter(skill for row in detailed for skill in row.get("skills") or [])
        described = [row for row in rows if row.get("tasks")]
        tasks = Counter(task for row in described for task in row["tasks"])
        return {
            "postings": len(rows),
            "senmun": sum(bool(row.get("senmun")) for row in rows),
            "firms": len({firm_key(row.get("company", "")) for row in rows}),
            "detailed": len(detailed),
            "skills": [{"name": name, "group": groups.get(name, "기타"), "count": count}
                       for name, count in skills.most_common(TOP_SKILLS)],
            "with_duties": len(described),
            "tasks": [{"name": name, "count": count} for name, count in tasks.most_common()],
            "education": _counts(row.get("education") for row in rows),
            "career": _counts(row.get("career") for row in rows),
        }

    by_role: dict[str, list[dict]] = {}
    for posting in opened:
        by_role.setdefault(posting.get("role") or "other", []).append(posting)
    role_rows = [{"id": role, "name": names.get(role, role), **profile(rows)} for role, rows in by_role.items()]
    order = list(names)
    role_rows.sort(key=lambda row: (-row["postings"], order.index(row["id"]) if row["id"] in order else len(order)))

    listed = {key for posting in opened for key in (firm_key(name) for name in posting.get("firms") or [])}
    return {
        "open": len(opened),
        "closed": len(postings) - len(opened),
        "senmun": sum(bool(posting.get("senmun")) for posting in opened),
        "listed_firms": len(listed),
        "overall": profile(opened),
        "roles": role_rows,
    }
