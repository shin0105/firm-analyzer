"""Firm names as the 인원배정 list writes them, taken apart.

The list names a firm's lab, not the firm: "어보브반도체(주) 서울연구소",
"(주)빅밸류 기업부설연구소", "Tmax R&D Center (주)티맥스소프트 연구소". Job boards,
병역일터's search and people name the company: "어보브반도체", "빅밸류".

    split_firm_name("어보브반도체(주) 서울연구소")
    -> FirmName(company="어보브반도체", lab="서울연구소", legal_form="주식회사", ...)

`company_name` is the same rule as `companyName` in frontend/src/lib/facts.ts, which
fills in 병역일터's search; keep the two in step.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

#: Legal-form marks as written, and the form each stands for.
LEGAL_FORM_NAMES = {
    "(주)": "주식회사", "주식회사": "주식회사",
    "(유)": "유한회사", "유한회사": "유한회사", "유한책임회사": "유한책임회사",
    "(재)": "재단법인", "재단법인": "재단법인",
    "(사)": "사단법인", "사단법인": "사단법인",
    "(학)": "학교법인", "학교법인": "학교법인",
    "(의)": "의료법인", "의료법인": "의료법인",
    "(합)": "합자회사", "합자회사": "합자회사", "합명회사": "합명회사",
}
#: The marks that split a company from its lab. The same set as the frontend's.
LEGAL_FORM = re.compile(r"\(주\)|\(유\)|\(재\)|\(사\)|주식회사|유한책임회사|유한회사")
ANY_LEGAL_FORM = re.compile("|".join(re.escape(mark) for mark in sorted(LEGAL_FORM_NAMES, key=len, reverse=True)))
#: A lab's own name in front of the legal form: "Tmax R&D Center (주)티맥스소프트 연구소".
LAB_FIRST = re.compile(r"center|lab\b", re.I)
LAB_WORDS = re.compile(r"(?:기업)?부설연구소|R&D\s*(?:센터|center)|연구소$", re.I)
ACADEMIC = re.compile(r"대학교|대학원|과학기술원")
ASCII_ONLY = re.compile(r"^[\x20-\x7e]*$")
ASCII_FIRST_WORD = re.compile(r"^[\x21-\x7e]+ ")


@dataclass(frozen=True)
class FirmName:
    """One name from a list of firms, split into what it says."""

    #: As written, with compatibility characters (㈜) and spacing normalised.
    listed: str
    #: The company's own name, without legal form or lab: what to search for.
    company: str
    #: The rest of the name, usually the lab ("기업부설연구소"); "" when there is none.
    lab: str
    #: 주식회사, 유한회사, 재단법인 …; None when the name carries no mark.
    legal_form: Optional[str]
    #: A university, graduate school or 과학기술원: its institutes are told apart by the whole name.
    academic: bool


def normalize_name(name: str) -> str:
    """㈜ -> (주), full-width forms folded, runs of whitespace -> one space."""
    return " ".join(unicodedata.normalize("NFKC", str(name or "")).split())


def company_name(listed: str) -> str:
    """The company in a row of the list: "어보브반도체(주) 서울연구소" -> "어보브반도체".

    A university's institutes keep the whole name. A name with no company in it
    ("AI Agent Lab 연구소", "AX연구소") is returned as it is.
    """
    name = normalize_name(listed)
    if ACADEMIC.search(name):
        return name
    before, *after = (part.strip() for part in LEGAL_FORM.split(name))
    if not after:
        # "일동 R&D 센터" is 일동. A short ASCII rest names no company.
        bare = LAB_WORDS.sub(" ", name).strip()
        if len(bare) < 3 and ASCII_ONLY.match(bare):
            return name
        if ASCII_FIRST_WORD.match(bare):
            return bare
        return bare.split()[0] if bare.split() else name
    rest = " ".join(after).strip()
    part = before if before and not LAB_FIRST.search(before) else (rest or before)
    part = re.sub(r"^(?:농업회사법인|농업법인)\s*", "", part)
    part = re.sub(r"\(.*$", "", part).strip()
    first = part.split()[0] if part.split() else ""
    first = re.sub(r"(.{2,}?)(?:기업)?부설.*$", r"\1", first)
    first = re.sub(r"(건축사사무소).*$", r"\1", first)
    return first or name


def legal_form(listed: str) -> Optional[str]:
    """The legal form a name is marked with, spelled out; None without a mark."""
    match = ANY_LEGAL_FORM.search(normalize_name(listed))
    return LEGAL_FORM_NAMES[match.group(0)] if match else None


def split_firm_name(listed: str) -> FirmName:
    """Company, lab and legal form of one listed name."""
    name = normalize_name(listed)
    academic = bool(ACADEMIC.search(name))
    company = company_name(name)
    lab = ""
    if not academic and company != name:
        rest = ANY_LEGAL_FORM.sub(" ", name)
        rest = rest.replace(company, " ", 1)
        lab = " ".join(rest.split()).strip(" -·,")
    return FirmName(listed=name, company=company, lab=lab, legal_form=legal_form(name), academic=academic)
