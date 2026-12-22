"""Writing rules for a cover letter. They are advice; only the claim checker can block."""

from __future__ import annotations

import re

from .evidence import strip_refs
from .models import Job, Note
from .text import is_chinese, paragraphs, sentences

_LIMITS = {
    "en": {"opening": 95, "body": 440, "paragraph": 160},
    "zh": {"opening": 170, "body": 800, "paragraph": 300},
}
_RESTATES = re.compile(
    r"\bI am applying for\b|\bI would like to apply\b|\bI am writing to apply\b|我想应聘|我申请贵公司|特此申请",
    re.I,
)
_CLICHES = re.compile(
    r"\b(?:team player|hard-?working|passionate about|think outside the box|proven track record|"
    r"dream job|perfect fit|detail-oriented|fast learner|self-starter)\b|"
    r"吃苦耐劳|抗压能力强|梦寐以求|完美契合",
    re.I,
)
_ABOUT_ME = re.compile(
    r"\bwhy I want\b|\bI want to\b|\bI hope to\b|\bgreat opportunity for me\b|\bmy dream\b|"
    r"我希望能够?得到|对我来说是",
    re.I,
)
_PLACEHOLDER = re.compile(r"\[[A-Z][^\]]{1,40}\]|<[a-z][^>]{1,40}>|\{\{.*?\}\}|XXX|TODO|待补")
_SELF_START = re.compile(r"^(?:I\b|My\b|我|本人)")
_EMPLOYER = re.compile(r"\byou\b|\byour\b|贵|你们|您", re.I)
_SKIP = re.compile(
    r"^(?:dear|re:|subject|sincerely|kind regards|best regards|尊敬的|主题|此致|敬礼|您好)", re.I
)


def _length(text: str, chinese: bool) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9]+", text)) if chinese else len(text.split())


def body_paragraphs(text: str) -> list[str]:
    """Paragraphs between the greeting and the closing."""
    return [
        p
        for p in paragraphs(strip_refs(text))
        if len(p) >= (15 if is_chinese(p) else 40) and not _SKIP.match(p)
    ]


def check_letter(text: str, job: Job | None = None) -> list[Note]:
    notes: list[Note] = []
    if found := _PLACEHOLDER.search(strip_refs(text)):
        notes.append(Note(code="placeholder_left", value=found.group(0)))
    body = body_paragraphs(text)
    if not body:
        return [*notes, Note(code="empty_letter")]
    chinese = is_chinese(" ".join(body))
    limits = _LIMITS["zh" if chinese else "en"]
    joined = "\n".join(body)

    if match := _RESTATES.search(body[0]):
        notes.append(Note(code="opening_restates_subject", value=match.group(0)))
    if (size := _length(body[0], chinese)) > limits["opening"]:
        notes.append(Note(code="opening_too_long", value=str(size), limit=str(limits["opening"])))
    if (size := _length(joined, chinese)) > limits["body"]:
        notes.append(Note(code="letter_too_long", value=str(size), limit=str(limits["body"])))
    for position, paragraph in enumerate(body[1:], start=2):
        if (size := _length(paragraph, chinese)) > limits["paragraph"]:
            notes.append(Note(code="paragraph_too_long", value=str(position), limit=str(limits["paragraph"])))
    if len(body) > 6:
        notes.append(Note(code="too_many_paragraphs", value=str(len(body)), limit="6"))
    if match := _CLICHES.search(joined):
        notes.append(Note(code="cliche", value=match.group(0)))
    if match := _ABOUT_ME.search(joined):
        notes.append(Note(code="about_your_wishes", value=match.group(0)))
    if job and job.org and job.org.lower() not in joined.lower():
        notes.append(Note(code="employer_not_named", value=job.org))

    every = [span.text for span in sentences(joined)]
    if len(every) >= 6:
        org = job.org.lower() if job and job.org else ""
        mine = sum(bool(_SELF_START.match(s)) for s in every)
        theirs = sum(bool(_EMPLOYER.search(s) or (org and org in s.lower())) for s in every)
        if mine / len(every) > 0.5:
            notes.append(Note(code="mostly_about_you", value=f"{mine}/{len(every)}", limit="50%"))
        if theirs / len(every) < 0.3:
            notes.append(Note(code="employer_rarely_mentioned", value=f"{theirs}/{len(every)}", limit="30%"))
    return notes
