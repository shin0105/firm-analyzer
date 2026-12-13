"""직무 (role), 역량 (skills) and 업무 유형 (tasks) of a posting, read from its text by keyword.

The keyword lists are data in job_roles.yml next to this file. Nothing here calls a
model, so a crawl costs no API quota and gives the same labels every time.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

import yaml

ROLES_FILE = Path(__file__).with_name("job_roles.yml")
OTHER_ROLE = {"id": "other", "name": "기타"}
#: How much a keyword counts by where it stands in the posting.
TITLE_WEIGHT, FIELD_WEIGHT, BODY_WEIGHT = 3, 2, 1
HANGUL = re.compile(r"[가-힣]")
#: "[BD본부] DevOps 엔지니어": tags in front of a title name the department, not the job.
LEAD_TAGS = re.compile(r"^\s*(?:[\[【][^\]】]{1,30}[\]】]\s*)+")


class RolesError(ValueError):
    """job_roles.yml is missing or malformed."""


def keyword_pattern(keyword: str) -> re.Pattern:
    """A keyword as a pattern: whole word for Latin spellings, anywhere for Korean."""
    escaped = re.escape(keyword.strip()).replace(r"\ ", r"\s*")
    if HANGUL.search(keyword):
        return re.compile(escaped, re.I)
    return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9#+])", re.I)


@lru_cache(maxsize=4)
def load_roles(path: Optional[str] = None) -> dict:
    """job_roles.yml with its keywords compiled: {"roles": [...], "skills": [...], "tasks": [...]}."""
    source = Path(path) if path else ROLES_FILE
    try:
        with open(source, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    except OSError as exc:
        raise RolesError(f"{source} 을(를) 읽을 수 없습니다: {exc}") from exc

    roles, skills, tasks = [], [], []
    for role in data.get("roles") or []:
        if not role.get("id") or not role.get("keywords"):
            raise RolesError("job_roles.yml: 직무마다 id와 keywords가 있어야 합니다.")
        roles.append({
            "id": role["id"], "name": role.get("name", role["id"]),
            "patterns": [keyword_pattern(str(keyword)) for keyword in role["keywords"]],
            "title_patterns": [keyword_pattern(str(keyword)) for keyword in role.get("title_keywords") or []],
        })
    for skill in data.get("skills") or []:
        if not skill.get("name") or not skill.get("match"):
            raise RolesError("job_roles.yml: 역량마다 name과 match가 있어야 합니다.")
        skills.append({
            "name": skill["name"], "group": skill.get("group", "기타"),
            "patterns": [keyword_pattern(str(spelling)) for spelling in skill["match"]],
        })
    for task in data.get("tasks") or []:
        if not task.get("name") or not task.get("match"):
            raise RolesError("job_roles.yml: 업무 유형마다 name과 match가 있어야 합니다.")
        tasks.append({
            "name": task["name"],
            "patterns": [keyword_pattern(str(spelling)) for spelling in task["match"]],
        })
    if not roles:
        raise RolesError("job_roles.yml: roles가 비어 있습니다.")
    if len({role["id"] for role in roles}) != len(roles) or OTHER_ROLE["id"] in {role["id"] for role in roles}:
        raise RolesError("job_roles.yml: 직무 id가 겹치거나 other를 쓰고 있습니다.")
    return {"version": data.get("version"), "roles": roles, "skills": skills, "tasks": tasks}


def role_names(path: Optional[str] = None) -> dict[str, str]:
    """Role id -> label, in the file's order, with 기타 last."""
    names = {role["id"]: role["name"] for role in load_roles(path)["roles"]}
    names[OTHER_ROLE["id"]] = OTHER_ROLE["name"]
    return names


def skill_groups(path: Optional[str] = None) -> dict[str, str]:
    """Skill label -> its group."""
    return {skill["name"]: skill["group"] for skill in load_roles(path)["skills"]}


def classify_role(title: str, field: str = "", body: str = "", path: Optional[str] = None) -> str:
    """The id of the role a posting mentions most; `other` when it mentions none.

    A role whose `title_keywords` the title names wins outright (the first such role
    in the file): those are job names, which the rest of a posting cannot outvote.
    Two kinds of title are scored instead: one that lists several jobs ("연구소,
    마케팅, 공장 채용"), and one where only a [tag] in front names the role while the
    job after it is another role's ("[BD본부] DevOps 엔지니어").
    """
    known = load_roles(path)["roles"]
    rest = LEAD_TAGS.sub("", title).strip()
    for role in known if title.count(",") < 2 else []:
        if not any(pattern.search(title) for pattern in role["title_patterns"]):
            continue
        tag_only = rest and not any(pattern.search(rest) for pattern in role["title_patterns"])
        if tag_only and any(pattern.search(rest) for other in known if other is not role
                            for pattern in other["patterns"]):
            break
        return role["id"]
    best, best_score = OTHER_ROLE["id"], 0
    for role in known:
        score = 0
        for pattern in role["patterns"]:
            score += TITLE_WEIGHT * bool(pattern.search(title))
            score += FIELD_WEIGHT * bool(field and pattern.search(field))
            score += BODY_WEIGHT * bool(body and pattern.search(body))
        if score > best_score:  # a tie keeps the role listed first
            best, best_score = role["id"], score
    return best


def extract_skills(texts: Iterable[str], path: Optional[str] = None) -> list[str]:
    """Every skill named in `texts`, in the file's order."""
    text = "\n".join(part for part in texts if part)
    if not text:
        return []
    return [
        skill["name"] for skill in load_roles(path)["skills"]
        if any(pattern.search(text) for pattern in skill["patterns"])
    ]


def task_names(path: Optional[str] = None) -> list[str]:
    """업무 유형 labels, in the file's order."""
    return [task["name"] for task in load_roles(path)["tasks"]]


def extract_tasks(lines: Iterable[str], path: Optional[str] = None) -> list[str]:
    """업무 유형 named in a posting's 담당업무 lines, in the file's order."""
    text = "\n".join(line for line in lines if line)
    if not text:
        return []
    return [
        task["name"] for task in load_roles(path)["tasks"]
        if any(pattern.search(text) for pattern in task["patterns"])
    ]
