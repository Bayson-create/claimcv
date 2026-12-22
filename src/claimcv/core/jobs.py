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
_LABELS = {
    "title": re.compile(
        r"(?mi)^\W*(?:job title|position|role|职位(?:名称)?|岗位(?:名称)?)\s*[:：]\s*(.{2,80})$"
    ),
    "org": re.compile(r"(?mi)^\W*(?:company|employer|公司(?:名称)?|雇主)\s*[:：]\s*(.{2,60})$"),
    "location": re.compile(r"(?mi)^\W*(?:location|(?:工作)?地点)\s*[:：]\s*(.{2,60})$"),
}


def _headline(text: str) -> dict[str, str]:
    """Title, employer and place as far as the posting names them itself."""
    first = next((line.strip("#* ") for line in text.splitlines() if line.strip("#* ")), "")
    match = _AT.match(first) or _HIRING.match(first)
    found = {key: value.strip() for key, value in match.groupdict().items() if value} if match else {}
    for key, label in _LABELS.items():
        if labelled := label.search(text):
            found[key] = labelled[1].strip()
    return {"title": first[:120], **found}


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
