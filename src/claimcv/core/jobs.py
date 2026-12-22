"""Turn a pasted or fetched job posting into structured requirements."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from .models import Job, Requirement
from .skills import find_skills

_BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "ul", "ol", "tr", "section"}
_MUST = re.compile(
    r"requirement|qualification|what (?:you|we).{0,24}(?:bring|need|have|look)|you (?:have|bring)|"
    r"must[- ]have|about you|who you are|your profile|minimum|dein profil|ihr profil|anforderung|"
    r"任职要求|岗位要求|职位要求|任职资格|我们希望你|基本要求",
    re.I,
)
_PLUS = re.compile(
    r"nice[- ]to[- ]have|preferred|bonus|plus(?:es)?\b|desirable|good to have|wünschenswert|加分|优先",
    re.I,
)
_OTHER = re.compile(
    r"responsibilit|what you.{0,6}ll do|you will|the role|your (?:tasks|role)|about (?:us|the)|benefit|"
    r"we offer|perks|how to apply|equal opportunity|aufgaben|wir bieten|岗位职责|工作职责|工作内容|"
    r"福利|关于我们|公司介绍|投递",
    re.I,
)
_BULLET = re.compile(r"^\s*(?:[-*•·▪◦–]|\d{1,2}[.)、])\s+|^\s*[（(]\d{1,2}[)）]\s*")
_OPTIONAL = re.compile(r"\b(?:is a plus|a plus|nice to have|preferred|ideally|bonus)\b|优先|加分", re.I)
_ANY_OF = re.compile(r"\bor\b|\beither\b|\bone of\b|/|或|任一|之一", re.I)


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.skip += 1
        elif tag in _BLOCK:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in "".join(parser.parts).split("\n")]
    joined = re.sub(r"(?m)^-\s*\n+(?=\S)", "- ", "\n".join(lines))
    return re.sub(r"\n{3,}", "\n\n", joined).strip()


def _heading(line: str) -> str | None:
    bare = line.strip().strip("#*:： ")
    if not bare or len(bare) > 70 or _BULLET.match(line) or re.search(r"[.!?。]$", bare):
        return None
    if _PLUS.search(bare):
        return "plus"
    if _MUST.search(bare):
        return "must"
    if _OTHER.search(bare):
        return "other"
    return None


def extract_requirements(text: str) -> list[Requirement]:
    """Requirements by section; without recognisable sections, bullets that name a skill."""
    section = "none"
    rows: list[tuple[str, str]] = []
    loose: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if heading := _heading(line):
            section = heading
            continue
        body = _BULLET.sub("", line).strip()
        if len(body) < 2 or len(body) > 400:
            continue
        kind = "plus" if section == "plus" or _OPTIONAL.search(body) else "must"
        if section in {"must", "plus"}:
            rows.append((kind, body))
        elif find_skills(body) and _BULLET.match(line):
            loose.append((kind, body))
    chosen = list(dict.fromkeys(rows or loose))[:40]
    return [
        Requirement(
            id=f"r{position}",
            text=body,
            kind="plus" if kind == "plus" else "must",
            skills=list(dict.fromkeys(name for name, _, _ in find_skills(body))),
        )
        for position, (kind, body) in enumerate(chosen, start=1)
    ]


def accepts_any(requirement: str) -> bool:
    """'Python or Go' is met by one of them; 'Python and Go' needs both."""
    return bool(_ANY_OF.search(re.sub(r"(?i)a/b|ci/cd|and/or", "", requirement)))


_AT = re.compile(
    r"^(?P<title>.{3,80}?)\s+(?:at|@)\s+(?P<org>[A-Z0-9][^,|(–]{1,60}?)(?:\s*[,|(–-]\s*(?P<location>[^)]{2,60})\)?)?$"
)
_HIRING = re.compile(
    r"^(?P<org>[\u3400-\u9fffA-Za-z0-9（）()·]{2,30}?)\s*(?:诚聘|招聘|急聘)[:：\s]*(?P<title>.{2,40})$"
)
_IS_HIRING = re.compile(
    r"^(?P<org>[A-Z0-9][^,.:|]{1,60}?) (?:is|are) (?:hiring|looking for|seeking|recruiting) (?:an? )?"
    r"(?P<title>[^,.;:]{3,80}?)(?=\s+(?:to|who|that|in|for|with|based)\b|\s*[,.;:]|$)"
)
# Boards print such a line above the posting itself.
_COVER_LINE = re.compile(
    r"(?i)^(?:about (?:the|this) (?:job|role|position)|job (?:description|details|summary)"
    r"|职位描述|岗位描述|职位详情)\s*[:：]?$"
)
_LABELS = {
    "title": re.compile(
        r"(?mi)^\W*(?:job title|position|role|职位(?:名称)?|岗位(?:名称)?)\s*[:：]\s*(.{2,80})$"
    ),
    "org": re.compile(r"(?mi)^\W*(?:company|employer|公司(?:名称)?|雇主)\s*[:：]\s*(.{2,60})$"),
    "location": re.compile(r"(?mi)^\W*(?:location|(?:工作)?地点)\s*[:：]\s*(.{2,60})$"),
}


_PREFIX = re.compile(
    r"^(?:(?:诚聘|招聘|急聘)?(?:岗位|职位)?(?:名称)?[:：]|[【\[](?:诚聘|招聘|急聘)[】\]]\s*"
    # In "招聘专员" the first word belongs to the title.
    r"|(?:诚聘|招聘|急聘)\s*(?!专员|经理|主管|顾问|总监|助理|负责人|专家|运营|协调|HR|BP)(?=[\u3400-\u9fffA-Z])"
    r"|(?:job title|position|role|we are hiring|now hiring|hiring)\s*[:：-]\s*)\s*",
    re.I,
)
# A line of its own under the title that reads like a name, with the place behind it if there is one.
_NAME_LINE = re.compile(
    r"^(?P<org>[A-Z0-9][\w&'’.-]*(?:\s+(?:[A-Z0-9&][\w&'’.-]*|of|and|the|for|de|och|und))*"
    r"|[\u3400-\u9fffA-Za-z0-9（）()]{2,30}(?:公司|集团|科技|银行|大学|学院|医院|研究院|研究所|事务所|中心|工作室))"
    r"(?:\s*[,，·|•–-]\s*(?P<location>[^,，·|•:：]{2,40}))?$"
)
# "Berlin, Germany" is a place. A missing employer is better than a wrong one in the letter.
_PLACE_LINE = re.compile(
    r"^(?:Aarhus|Amsterdam|Austin|Barcelona|Beijing|Bergen|Berlin|Boston|Bristol|Brussels|Cambridge|Chicago|Copenhagen|Dublin"
    r"|Edinburgh|Eindhoven|Geneva|Gothenburg|Hamburg"
    r"|Helsinki|Hong Kong|Lisbon|London|Los Angeles|Lyon|Madrid|Malm[oö]|Milan|Munich|New York|Oslo|Paris"
    r"|Prague|Rome|San Francisco|Seattle|Shanghai|Shenzhen|Singapore|Stockholm|Sydney|Tokyo"
    r"|Toronto|Uppsala|Vienna|Warsaw|Zurich|北京|上海|深圳|广州|杭州|成都|南京|武汉|苏州|西安)(?:\s*[,，·(（/].*)?$"
    r"|^[^,，]{2,30},\s*(?:Austria|Belgium|Canada|China|Denmark|Finland|France|Germany|India|Ireland|Italy|Japan"
    r"|Netherlands|Norway|Poland|Portugal|Spain|Sweden|Switzerland"
    r"|UK|United Kingdom|USA|United States|[A-Z]{2})$"
)
_NOT_A_NAME = re.compile(
    r"\b(?:about|role|job|description|requirements?|qualifications?|responsibilit|summary|overview|full[- ]time"
    r"|part[- ]time|remote|hybrid|on-?site|permanent|contract|salary|location|who we are"
    r"|what you|you will|posted)",
    re.I,
)


def _headline(text: str) -> dict[str, str]:
    """Title, employer and place as far as the posting names them itself."""
    lines = [line.strip("#* ") for line in text.splitlines() if line.strip("#* ")]
    lines = [line for line in lines[:4] if not _COVER_LINE.match(line)][:2]
    first = lines[0] if lines else ""
    first = _PREFIX.sub("", first) or first
    match = _IS_HIRING.match(first) or _AT.match(first) or _HIRING.match(first)
    found = {key: value.strip() for key, value in match.groupdict().items() if value} if match else {}
    if not match and len(lines) == 2 and len(lines[1]) <= 70 and not _NOT_A_NAME.search(lines[1]):
        if _PLACE_LINE.match(lines[1]):
            found = {"location": lines[1]}
        elif name := _NAME_LINE.match(lines[1]):
            found = {key: value.strip() for key, value in name.groupdict().items() if value}
    for key, label in _LABELS.items():
        if (labelled := label.search(text)) and not (match and key == "title"):
            found[key] = labelled[1].strip()
    found.setdefault("title", first)
    found["title"] = found["title"][:120]
    return found


def parse_job(text: str, *, title: str = "", org: str = "", location: str = "", url: str = "") -> Job:
    if re.search(r"<(?:p|div|li|ul|br|h\d)\b", text, re.I):
        text = html_to_text(text)
    text = text.strip()
    found = _headline(text)
    return Job(
        title=title or found["title"],
        org=org or found.get("org", ""),
        location=location or found.get("location", ""),
        url=url,
        text=text,
        requirements=extract_requirements(text),
    )


_TRACKING = re.compile(r"([?&])(?:utm_[^=&]+|gh_src|source|ref|trk|lever-source[^=&]*)=[^&#]*", re.I)


def dedup_key(*, url: str, org: str, title: str) -> str:
    """The posting's address when there is one, otherwise employer and title."""
    if url.strip():
        cleaned = _TRACKING.sub(r"\1", url.strip())
        cleaned = re.sub(r"[?&]+(?=$|#)", "", re.sub(r"([?&])&+", r"\1", cleaned))
        return "url:" + cleaned.rstrip("/").lower()
    return "name:" + "|".join(re.sub(r"\s+", " ", part).strip().lower() for part in (org, title))
