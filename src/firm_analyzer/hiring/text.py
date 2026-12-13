"""Posting pages as plain lines, without contact details, split into sections."""

from __future__ import annotations

import html
import re
from typing import Optional

DROPPED_BLOCKS = re.compile(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", re.S | re.I)
#: Inline images can be megabytes of base64; they carry no text.
IMAGES = re.compile(r"<img\b[^>]*>", re.I)
BLOCK_END = re.compile(r"<br\s*/?>|</(?:p|div|li|tr|h[1-6]|dd|dt|td|th|ul|ol|table|section)>", re.I)
#: A block also starts a line: `<span>이런 일을 해요</span><ul><li>…` is a heading and its list.
BLOCK_START = re.compile(r"<(?:p|div|li|tr|h[1-6]|dd|dt|ul|ol|dl|table|section|article)\b[^>]*>", re.I)
TAG = re.compile(r"<[^>]+>")
SESSION_ID = re.compile(r";jsessionid=[^?\"'#]*", re.I)

#: Phone and fax numbers, and e-mail addresses. Postings name a contact person; the
#: site that carries the posting is the place to find them, not this project's data.
PHONE = re.compile(
    r"(?<!\d)(?:0\d{1,2}[-.)\s]{0,2}\d{3,4}[-.\s]{1,2}\d{4}"   # 02-123-4567, 010 1234 5678
    r"|1[568]\d\d[-.\s]\d{4})(?!\d)")                          # 1588-1234 (대표번호)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CONTACT_LINE = re.compile(r"담당자|문의|연락처|전화|휴대폰|핸드폰|팩스|\bTEL\b|\bFAX\b|E-?mail|이메일", re.I)

BULLET = re.compile(r"^\s*(?:[-–—·•∙‧ㆍ▪▫■□▶▷►◆◇○●◦※*+>]|ㅇ\s|o\s|\(?\d{1,2}[.)]\s|[①-⑳])\s*")
DECORATION = re.compile(r"^[\s\[\]【】<>〈〉《》「」『』()■□▶▷►◆◇○●◦※*#:：\-–—·•∙ㆍ▪|=~\d.]+|[\s\[\]【】<>〈〉《》「」『』()■□▶▷►◆◇○●◦※*#:：\-–—·•∙ㆍ▪|=~]+$")

#: What a heading line says its section holds. `other` ends a section we keep.
HEADINGS = {
    "duties": re.compile(
        r"담당\s*업무|주요\s*업무|업무\s*(?:내용|소개|안내)|수행\s*업무|직무\s*(?:내용|소개|설명)|하는\s*일|주요\s*역할"
        r"|합류하시?면\s*(?:함께\s*)?(?:할|하게\s*될)\s*(?:업무|일)|이런\s*(?:일|업무)[을를]?\s*(?:합니다|해요|하게|함께|담당|수행)"
        r"|key responsibilit\w*|roles? (?:and|&) responsibilit\w*|responsibilit\w*|what you(?:'|’)?ll (?:be doing|do)"
        r"|what you will do|job description|key role|about the role|your role", re.I),
    "requirements": re.compile(
        r"자격\s*(?:요건|사항|조건)|지원\s*자격|필수\s*(?:요건|사항|역량|조건|자격)|필요\s*(?:역량|경험|자격)"
        r"|(?:basic|minimum|required|key) qualifications?|requirements?|qualifications?"
        r"|who you are|what we(?:'|’)?re looking for|what you(?:'|’)?ll need|must[- ]haves?"
        r"|이런\s*분들?(?:을|과)\s*(?:찾|원|기다|함께)|(?:경험|역량)이?\s*있는\s*분을?\s*(?:찾|원|기다)", re.I),
    "preferred": re.compile(
        r"우대\s*(?:사항|요건|조건|역량)|preferred (?:qualifications?|skills?|experiences?)|preferred|nice[- ]to[- ]haves?"
        r"|bonus points?|pluses|이런\s*분들?이?라?면\s*더|(?:이런|다음)\s*(?:경험|역량)이?\s*(?:있다면|있으면)\s*더", re.I),
    "other": re.compile(
        r"전형\s*(?:절차|방법|안내)|채용\s*(?:절차|프로세스|과정)|근무\s*(?:조건|환경|지|형태|시간|처)|복리\s*후생|복지|혜택"
        r"|제출\s*서류|접수\s*(?:방법|기간)|지원\s*(?:방법|서류|절차)|기타\s*(?:사항|안내)|유의\s*사항|참고\s*사항"
        r"|회사\s*소개|기업\s*소개|팀\s*소개|급여|연봉|모집\s*(?:부문|분야|인원|요강)|사용\s*기술|기술\s*스택|개발\s*환경"
        r"|tech stack|benefit|process|about us", re.I),
}
MAX_HEADING = 24
#: "주요 업무 (이런 업무를 수행합니다)": the words in brackets explain the heading and are not part of it.
HEADING_NOTE = re.compile(r"(?<=\S)\s*[(（][^()（）]{2,40}[)）]?\s*$")
MAX_ITEMS = 12
MAX_ITEM_CHARS = 200


def strip_session(url: str) -> str:
    """A link without the server's session id, so it still works tomorrow."""
    return SESSION_ID.sub("", html.unescape(url))


def to_lines(markup: str) -> list[str]:
    """The visible text of an HTML fragment, one block per line, blanks dropped."""
    markup = DROPPED_BLOCKS.sub(" ", markup)
    markup = IMAGES.sub(" ", markup)
    markup = BLOCK_START.sub("\n", BLOCK_END.sub("\n", markup))
    text = html.unescape(TAG.sub(" ", markup)).replace("\xa0", " ")
    lines = (" ".join(line.split()) for line in text.splitlines())
    return [line for line in lines if line]


def to_text(markup: str) -> str:
    return " ".join(to_lines(markup))


def scrub(text: str) -> str:
    """`text` with phone numbers and e-mail addresses taken out."""
    return " ".join(EMAIL.sub("", PHONE.sub("", text)).split())


def has_contact(text: str) -> bool:
    return bool(PHONE.search(text) or EMAIL.search(text))


def heading_kind(line: str) -> Optional[str]:
    """duties | requirements | preferred | other when `line` is a section heading."""
    bare = DECORATION.sub("", DECORATION.sub("", line)).strip()
    bare = HEADING_NOTE.sub("", bare).strip() or bare
    if not bare or len(bare) > MAX_HEADING:
        return None
    best: Optional[tuple[int, str]] = None
    for kind, pattern in HEADINGS.items():
        match = pattern.search(bare)
        # The keyword has to be most of the line: "담당업무" is a heading, a sentence
        # that mentions 담당업무 is not.
        if match and len(bare) - (match.end() - match.start()) <= 10:
            # The word that comes first names the section: "Preferred Qualifications" is
            # 우대사항, "자격요건 및 우대사항" is 자격요건.
            if best is None or match.start() < best[0]:
                best = (match.start(), kind)
    return best[1] if best else None


def clean_item(line: str) -> str:
    # Twice: a sub-point is often written "· + …".
    return scrub(BULLET.sub("", BULLET.sub("", line))).strip(" :：-")


def _items(lines: list[str]) -> list[str]:
    """Bullets of one section. A line without a bullet mark continues the one before
    when the section is bulleted (boards break a sentence across elements)."""
    bulleted = sum(bool(BULLET.match(line)) for line in lines) * 2 >= len(lines) and len(lines) > 1
    items: list[str] = []
    for line in lines:
        if has_contact(line) and CONTACT_LINE.search(line):
            continue
        text = clean_item(line)
        if not text:
            continue
        if bulleted and items and not BULLET.match(line) and len(items[-1]) + len(text) < MAX_ITEM_CHARS:
            items[-1] = f"{items[-1]} {text}"
        else:
            items.append(text)
    return [item[:MAX_ITEM_CHARS] for item in items if len(item) > 1][:MAX_ITEMS]


def split_sections(lines: list[str]) -> dict[str, list[str]]:
    """담당업무, 자격요건 and 우대사항 of a posting body, by its own headings.

    Postings are free text, so a body without recognisable headings gives empty lists
    rather than a guess.
    """
    found: dict[str, list[str]] = {"duties": [], "requirements": [], "preferred": []}
    current: Optional[str] = None
    for line in lines:
        kind = heading_kind(line)
        if kind is not None:
            current = kind
            continue
        if current in found:
            found[current].append(line)
    return {kind: _items(body) for kind, body in found.items()}
