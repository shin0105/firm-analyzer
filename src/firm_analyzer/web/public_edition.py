"""
The edition of a firm's summary that the public site shows.

The site is about which firms are on the 인원배정 list and what they do. Postings
go stale within weeks, so no summary is published with its hiring section. What a
firm is hiring for comes from the dated crawl instead (`firm_analyzer.hiring`),
and each firm's page links to 병역일터.

Deep-research profiles are also shortened.

`firm_results/` keeps the full record: classification evidence, taxonomy ids,
the research method and every URL. A reader of the site needs the company, not
the bookkeeping, so `firm-export-site` publishes this edition instead:

- no 세분류 block (the page already lists the labels), evidence or method,
- no `채용·전문연구요원` section and no `확인하지 못한 것` list; caveats inside
  the prose stay,
- no sentences about how the profile was made or classified,
- addresses become links on the words before them, and the sources one line
  of site names.

Summaries from the ordinary pipeline have none of this and only lose their
hiring parts.
"""

import re
from typing import Optional
from urllib.parse import urlsplit

from firm_analyzer.core.results import SOURCES_HEADING, parse_summary_header, summary_body

DROPPED_SECTIONS = ("채용·전문연구요원", "전문연구요원 관점", "확인하지 못한 것")
HEADER_FIELDS = ("Address", "Category", "Official Webpage", "Webpage Confidence")

#: Bullets that explain a label rather than the company.
JUDGEMENT = re.compile(r"^(?:사람인 업종|분류|업종|섹터|사업모델)\s?(?:판단|근거)")
#: Sentences about the research itself: earlier summaries, taxonomy ids and rules.
ABOUT_RESEARCH = re.compile(
    r"(?:옛|이전|기존|예전) (?:요약|파이프라인)|조사 전 자료|taxonomy|\bv\d+ |\b[a-z]+(?:_[a-z]+)+\b"
    r"|규칙(?:상|에 따라|대로)[^.]*(?:분류|보았|두었)"
)
SCRIPT_ONLY = re.compile(r"스크립트(?:로|가)[^.]*(?:못|없|구조|표시|렌더링|불러)")
PAREN_ABOUT_RESEARCH = re.compile(r"\s*\((?:[^()]*스크립트[^()]*|[^()]*확인하지 못한 것[^()]*|내용은 읽지 않음|감사보고서는 출처로 쓰지 않음|identity \w+)\)")

#: "사람인 카드" is the research's name for the firm's page there. The particle after it
#: changes, because 카드 ends in a vowel and 사람인 in a consonant.
SARAMIN_CARD = re.compile(r"사람인 카드(와|는|가|를|로|라)?")
PARTICLES = {"와": "과", "는": "은", "가": "이", "를": "을", "로": "으로", "라": "이라"}

#: Headings and bullet labels of a pipeline summary that are about applying for a job.
#: Only the label counts: a firm that sells recruiting software keeps its business text.
HIRING_LABEL = re.compile(
    r"^(?:[가-힣A-Za-z&·/ ]{0,12} )?(?:채용|커리어|경력 기회|인재|모집|전문연구요원|병역특례|지원 ?자격|자격 ?요건|"
    r"우대 ?사항|전형|근무 ?(?:조건|환경|지)|복리 ?후생|복지)")
#: "채용 플랫폼" is a product, not a job offer.
HIRING_PRODUCT = re.compile(r"채용[^:]{0,12}(?:플랫폼|솔루션|서비스|시스템|소프트웨어)")
#: A sentence that offers or describes a job, wherever it stands.
HIRING_SENTENCE = re.compile(
    r"병역 ?(?:특례|지정|혜택)|전문연구요원|(?:채용|모집) ?(?:공고|정보|절차|가능|진행|중(?:$|[ .이]))"
    r"|(?:인력|인재|연구원|연구보조원|엔지니어|Fellow|경력직|신입|동료)[^.]{0,12}(?:채용|모집)")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
BOLD_LINE = re.compile(r"^\*\*(.+?)\*\*:?\s*$")
LABELLED_BULLET = re.compile(r"^(\s*)(?:[-*+]|\d+\.)\s+(?:\*\*(.+?)\*\*|([^:*]{1,30}):)")

URL = r"https?://[^\s()<>\[\]]+"
SENTENCE_END = re.compile(r"(?<=[가-힣)\]”’'\"]\.)\s+")
LABEL = re.compile(r"^([^:：.()\[\]]{1,30}): +")

SITE_NAMES = {
    "saramin.co.kr": "사람인", "jobkorea.co.kr": "잡코리아", "wanted.co.kr": "원티드", "catch.co.kr": "캐치",
    "rememberapp.co.kr": "리멤버", "jasoseol.com": "자소설닷컴", "innoforest.co.kr": "혁신의숲",
    "nextunicorn.kr": "넥스트유니콘", "demoday.co.kr": "데모데이", "openbizdata.com": "오픈비즈데이터",
    "greenhouse.io": "Greenhouse", "kind.krx.co.kr": "KIND", "dart.fss.or.kr": "DART",
    "unicornfactory.co.kr": "유니콘팩토리", "venturesquare.net": "벤처스퀘어", "byline.network": "바이라인네트워크",
    "dealsite.co.kr": "딜사이트", "mt.co.kr": "머니투데이", "mtn.co.kr": "머니투데이방송", "hankyung.com": "한국경제",
    "ddaily.co.kr": "디지털데일리", "hellot.net": "헬로티", "dailypharm.com": "데일리팜", "etnews.com": "전자신문",
    "biospectator.com": "바이오스펙테이터", "medigatenews.com": "메디게이트뉴스", "asiae.co.kr": "아시아경제",
    "boannews.com": "보안뉴스", "daum.net": "다음뉴스", "naver.com": "네이버", "bizwatch.co.kr": "비즈워치",
    "zdnet.co.kr": "지디넷코리아", "fnnews.com": "파이낸셜뉴스", "kidd.co.kr": "산업일보", "newstomato.com": "뉴스토마토",
    "inews24.com": "아이뉴스24", "medicaltimes.com": "메디칼타임즈", "economist.co.kr": "이코노미스트",
    "dailymedi.com": "데일리메디", "heraldk.com": "헤럴드경제", "heraldcorp.com": "헤럴드경제",
    "ceoscoredaily.com": "CEO스코어데일리", "ibtomato.com": "IB토마토", "journalist.or.kr": "기자협회보",
    "pstatic.net": "증권사 리포트", "alphasquare.co.kr": "증권사 리포트", "sedaily.com": "서울경제",
    "mk.co.kr": "매일경제", "chosun.com": "조선일보", "yna.co.kr": "연합뉴스", "edaily.co.kr": "이데일리",
    "platum.kr": "플래텀", "prnewswire.com": "PR뉴스와이어", "datanet.co.kr": "데이터넷",
}


def is_deep_profile(summary: str) -> bool:
    return parse_summary_header(summary).fields.get("Method", "").startswith("deep-research")


def _host(url: str) -> str:
    return re.sub(r"^(?:www|m)\.", "", urlsplit(url).netloc.lower())


def _base(host: str) -> str:
    """The registrable part, near enough to see that two addresses are one company's."""
    parts = host.split(".")
    keep = 3 if len(parts) > 2 and parts[-2] in ("co", "or", "ac", "go", "re", "ne") else 2
    return ".".join(parts[-keep:])


def site_name(url: str, homepage: str = "") -> str:
    host = _host(url)
    if homepage and _base(host) == _base(_host(homepage)):
        return "회사 홈페이지"
    for domain, name in SITE_NAMES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host


def source_line(sources: str, homepage: str = "") -> str:
    """`- [address](url)` lines as one line of site names, every link kept."""
    seen: dict[str, int] = {}
    links = []
    for url in dict.fromkeys(re.findall(r"\]\((https?://[^\s]+)\)\s*$", sources, re.M)):
        name = site_name(url, homepage)
        seen[name] = seen.get(name, 0) + 1
        # The viewer's link pattern stops at a closing bracket inside an address.
        href = url.replace("(", "%28").replace(")", "%29")
        links.append(f"[{name}{f' {seen[name]}' if seen[name] > 1 else ''}]({href})")
    return " · ".join(links)


def link_addresses(text: str) -> str:
    """Put bare addresses behind the words they belong to."""
    def href(url: str) -> tuple[str, str]:
        trimmed = url.rstrip(".,;:'\"")
        return trimmed, url[len(trimmed):]

    def named(match: re.Match) -> str:
        url, tail = href(match["url"])
        return f"{match['lead']}[{match['name'].strip()}]({url}){tail}"

    # 채용 페이지(https://…), 채용 페이지(https://…, 2026-11 기준) and 채용 페이지: https://…
    text = re.sub(rf"(?P<lead>^|[\s:,(])(?P<name>[가-힣A-Za-z0-9·&' ]{{2,24}}?)\((?P<url>{URL})\)", named, text)
    text = re.sub(
        rf"(?P<lead>^|[\s:,(])(?P<name>[가-힣A-Za-z0-9·&' ]{{2,24}}?)\((?P<url>{URL}), ",
        lambda m: "{}[{}]({})(".format(m["lead"], m["name"].strip(), href(m["url"])[0]), text)
    text = re.sub(rf"(?P<lead>^)(?P<name>[가-힣A-Za-z0-9·& ]{{2,24}}): (?P<url>{URL})", named, text)
    # Anything left over.
    text = re.sub(rf"(?<!\]\()(?P<url>{URL})", lambda m: "[링크]({}){}".format(*href(m["url"])), text)
    return re.sub(r"(\]\([^)\s]+\)) +([.,])", r"\1\2", text)


def _clean_item(item: str) -> str:
    """One bullet's text without the sentences about the research; "" when none is left."""
    if JUDGEMENT.match(item):
        return ""
    item = PAREN_ABOUT_RESEARCH.sub("", item)
    item = item.replace("신원 확인 수준 낮음: ", "")
    item = SARAMIN_CARD.sub(lambda m: "사람인" + PARTICLES.get(m[1] or "", m[1] or ""), item)
    label = LABEL.match(item)
    prefix = label.group(0) if label else ""
    kept = []
    for sentence in SENTENCE_END.split(item[len(prefix):]):
        bare = re.sub(URL, "", sentence)
        if ABOUT_RESEARCH.search(bare):
            continue
        if SCRIPT_ONLY.search(bare):
            address = re.search(URL, sentence)
            if address:  # the link is still useful, the note on reading it is not
                name = "채용 페이지" if "채용" in prefix + sentence else "회사 페이지"
                kept.append(f"[{name}]({address.group(0).rstrip('.,;:')})")
            continue
        kept.append(sentence)
    rest = " ".join(kept).strip()
    if len(kept) == 1 and rest.startswith("[") and rest.endswith(")") and " " not in rest.partition("](")[2]:
        prefix = ""  # only a named link is left, and it needs no label
    return link_addresses(prefix + rest).strip() if rest else ""


def clean_body(body: str) -> str:
    out: list[str] = []
    section_start = 0
    skip_section = False
    dropped_indent: Optional[int] = None

    def close_section() -> None:
        # A heading with nothing under it goes too.
        if section_start < len(out) and out[section_start].startswith("## ") \
                and not any(line.strip() for line in out[section_start + 1:]):
            del out[section_start:]

    for line in body.splitlines():
        if line.startswith("## "):
            close_section()
            section_start = len(out)
            skip_section = line[3:].strip() in DROPPED_SECTIONS
            dropped_indent = None
        if skip_section:
            continue
        bullet = re.match(r"^(\s*)([-*] )(.*)$", line)
        if not bullet:
            out.append(line)
            continue
        indent = len(bullet[1])
        if dropped_indent is not None and indent > dropped_indent:
            continue  # sub-points of a dropped bullet
        dropped_indent = None
        text = _clean_item(bullet[3])
        if text:
            out.append(f"{bullet[1]}{bullet[2]}{text}")
        else:
            dropped_indent = indent
    close_section()
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _is_hiring(label: str) -> bool:
    label = re.sub(r"[*:]|^\W*\d*\.?\s*", "", label).strip()
    return bool(HIRING_LABEL.match(label)) and not HIRING_PRODUCT.search(label)


def drop_hiring(summary: str) -> str:
    """A pipeline summary without the parts about jobs at the firm.

    The pipeline's model used headings, bold lines and labelled bullets for them,
    so all three are recognised. A part ends at the next title of its own level or
    above; a bullet takes its sub-points with it.
    """
    lines = summary.splitlines()
    start = parse_summary_header(summary).end_line
    out = lines[:start]
    skip_level: Optional[int] = None
    skip_indent: Optional[int] = None
    for line in lines[start:]:
        heading, bold = HEADING.match(line), BOLD_LINE.match(line)
        if heading or bold:
            level = len(heading[1]) if heading else 7
            if skip_level is None or level <= skip_level:
                skip_level = level if _is_hiring(heading[2] if heading else bold[1]) else None
            skip_indent = None
        if skip_level is not None:
            continue
        indent = len(line) - len(line.lstrip())
        if skip_indent is not None:
            if line.strip() and indent > skip_indent:
                continue
            skip_indent = None
        bullet = LABELLED_BULLET.match(line)
        if bullet and _is_hiring(bullet[2] or bullet[3]):
            skip_indent = indent
            continue
        if HIRING_SENTENCE.search(line) and not heading and not bold:
            kept = [part for part in SENTENCE_END.split(line) if not HIRING_SENTENCE.search(part)]
            line = " ".join(kept)
            if not line.strip():
                continue
        out.append(line)
    if out == lines:
        return summary
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n"


def public_summary(summary: str, segmentation: Optional[dict] = None, taxonomy: Optional[dict] = None) -> str:
    """The published text of a summary: no hiring, and a profile in its short form."""
    if not is_deep_profile(summary):
        return drop_hiring(summary)
    header = parse_summary_header(summary)
    address = re.search(r"https?://[^\s)\]]+", header.fields.get("Official Webpage", ""))
    homepage = address.group(0) if address else ""

    head = [f"# {header.name}", ""] if header.name else []
    head += [f"**{key}:** {header.fields[key]}" for key in HEADER_FIELDS if header.fields.get(key)]
    parts = ["\n".join(head), clean_body(summary_body(summary, segmentation, taxonomy))]
    _, found, sources = summary.partition(f"\n{SOURCES_HEADING}\n")
    line = source_line(sources, homepage) if found else ""
    if line:
        parts.append(f"{SOURCES_HEADING}\n\n{line}")
    return "\n\n".join(parts) + "\n"


def public_provenance(record: dict) -> None:
    """Keep the day a profile was researched; drop how and any relabelling."""
    if record.get("researched_at"):
        record["researched_at"] = record["researched_at"][:10]
    record["research_method"] = None
    record["relabelled_at"] = None


def public_segmentation(segmentation: Optional[dict]) -> Optional[dict]:
    """The labels and their confidence, without evidence or versions."""
    if not segmentation:
        return segmentation
    hidden = ("researched_at", "method_version", "taxonomy_version")
    public = {key: value for key, value in segmentation.items() if key not in hidden}
    public["evidence"] = {}
    return public
