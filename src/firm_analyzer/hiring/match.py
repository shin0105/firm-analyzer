"""Which firm on the 인원배정 list a posting belongs to.

The list names labs ("(주)빅밸류 기업부설연구소"), boards name companies ("주식회사
빅밸류") or, on 병역일터, the lab again. A posting belongs to a listed firm when,
ignoring legal forms, spacing and punctuation (`roster.firm_key`):

  1. its firm name is the listed name, or
  2. its firm name is the company part of a listed name, or
  3. the company part of its firm name is the company part of a listed name.

Only whole names are compared, never prefixes, so 캐리 does not match 캐리마. A
company with several labs on the list gets the posting on each of them.

Names no rule can join (a board writes 바즈바이오메딕, the list "R&D Center
Bazbiomedic") go in data/hiring_aliases.csv: 게시_이름, 명단_이름, 근거.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Optional

from firm_analyzer.config import BASE_DIR
from firm_analyzer.core.names import company_name, split_firm_name
from firm_analyzer.core.roster import firm_key

ALIASES_CSV = "hiring_aliases.csv"

#: A company key this short is too little to tell two companies apart.
MIN_KEY = 2


def load_aliases(path: Optional[Path] = None) -> dict[str, str]:
    """`firm_key` of a name as a board writes it -> the name on the list."""
    path = path or BASE_DIR / "data" / ALIASES_CSV
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        return {}
    return {
        firm_key(row.get("게시_이름", "")): (row.get("명단_이름") or "").strip()
        for row in rows if firm_key(row.get("게시_이름", "")) and (row.get("명단_이름") or "").strip()
    }


class FirmMatcher:
    def __init__(self, listed_names: Iterable[str], aliases: Optional[dict[str, str]] = None):
        self.by_name: dict[str, list[str]] = {}
        self.by_company: dict[str, list[str]] = {}
        self.aliases = aliases or {}
        for name in dict.fromkeys(listed_names):
            self.by_name.setdefault(firm_key(name), []).append(name)
            parts = split_firm_name(name)
            if parts.academic:
                continue  # a university's institutes share its name; only the whole name counts
            key = firm_key(parts.company)
            if len(key) >= MIN_KEY:
                self.by_company.setdefault(key, []).append(name)

    def match(self, company: str) -> list[str]:
        """The listed names `company` posts for; empty when it is not on the list."""
        key = firm_key(company)
        if not key:
            return []
        alias = self.aliases.get(key)
        if alias and firm_key(alias) in self.by_name:  # an alias to a name that left the list is ignored
            return list(self.by_name[firm_key(alias)])
        if key in self.by_name:
            return list(self.by_name[key])
        if key in self.by_company:
            return list(self.by_company[key])
        reduced = firm_key(company_name(company))
        if len(reduced) >= MIN_KEY and reduced in self.by_company:
            return list(self.by_company[reduced])
        return []
