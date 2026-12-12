"""One job posting, in the shape every board is reduced to."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, fields
from dataclasses import field as default
from typing import Optional

#: `career`: who may apply by experience.
CAREERS = {"new": "신입", "experienced": "경력", "both": "신입·경력", "any": "경력 무관"}
#: `education`: the lowest degree a posting accepts, lowest first.
EDUCATIONS = {
    "any": "학력 무관", "high_school": "고졸 이상", "associate": "전문학사 이상",
    "bachelor": "학사 이상", "master": "석사 이상", "doctor": "박사",
}
#: Kept on this machine only: the posting's own sentences. See `store.public_posting`.
TEXT_FIELDS = ("duties", "requirements", "preferred")
DATE = re.compile(r"(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})")


@dataclass
class Posting:
    #: "<source>:<the board's own number>", stable across crawls.
    id: str
    source: str
    #: The posting on its board, without session ids.
    url: str
    title: str
    #: The firm as the board writes it.
    company: str
    #: The board lists it as open to 전문연구요원 (병역일터's filter, R&D Job's 채용관).
    senmun: bool = False
    posted: Optional[str] = None
    closes: Optional[str] = None
    career: Optional[str] = None
    education: Optional[str] = None
    employment: Optional[str] = None
    salary: Optional[str] = None
    location: Optional[str] = None
    headcount: Optional[str] = None
    #: The board's own 직무 line: NCS 분류 on R&D Job, 담당업무 on 병역일터.
    field: Optional[str] = None
    #: A role id of job_roles.yml, the skills the text names, and the 업무 유형 of its 담당업무.
    role: Optional[str] = None
    skills: list = default(default_factory=list)
    tasks: list = default(default_factory=list)
    duties: list = default(default_factory=list)
    requirements: list = default(default_factory=list)
    preferred: list = default(default_factory=list)
    #: The posting's own page was read, so the text fields and skills are complete.
    detailed: bool = False
    #: 업체명 on the active 인원배정 list this posting belongs to; empty when none.
    firms: list = default(default_factory=list)
    #: ISO times of the crawls that first and last saw it, and whether the last one did.
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    open: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Posting":
        known = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})


def parse_date(text: Optional[str]) -> Optional[str]:
    """The first date in `text` as YYYY-MM-DD; None for 상시채용 and the like."""
    match = DATE.search(text or "")
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def parse_career(text: Optional[str]) -> Optional[str]:
    text = text or ""
    new, experienced = "신입" in text, "경력" in text and "경력무관" not in text.replace(" ", "")
    if new and experienced:
        return "both"
    if new:
        return "new"
    if experienced:
        return "experienced"
    if "무관" in text:
        return "any"
    return None


def parse_education(text: Optional[str]) -> Optional[str]:
    """The lowest degree named: "대학원 석사졸업 이상" -> master."""
    text = (text or "").replace(" ", "")
    if not text:
        return None
    if "석사" in text:
        return "master"
    if "박사" in text:
        return "doctor"
    if "대학원" in text:
        return "master"
    if re.search(r"전문대|초대졸|2[,·~]?3?년제|전문학사", text):
        return "associate"
    if re.search(r"대학|대졸|학사|4년제", text):
        return "bachelor"
    if re.search(r"고졸|고등학교", text):
        return "high_school"
    if "무관" in text:
        return "any"
    return None
