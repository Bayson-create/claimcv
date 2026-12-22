"""Match requirements to evidence and decide whether an application is worth writing."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .evidence import EvidenceIndex
from .jobs import accepts_any
from .models import Coverage, Decision, Job, MatchReport, Requirement, RequirementMatch
from .text import overlap, tokens

_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|-\s*\d{1,2}|–\s*\d{1,2})?\s*(?:years?|yrs?|年)", re.I)
_DEGREES: tuple[tuple[int, re.Pattern[str]], ...] = (
    (3, re.compile(r"\bPh\.?D\b|doctorate|doctoral|博士", re.I)),
    (2, re.compile(r"\bM\.?Sc\b|\bmaster(?:'s|s)?\b(?= degree| of| in|'s)|硕士", re.I)),
    (1, re.compile(r"\bB\.?Sc\b|\bbachelor|\bdegree\b|本科|学士", re.I)),
)
_CEFR = {
    "a1": 1,
    "a2": 2,
    "b1": 3,
    "b2": 4,
    "c1": 5,
    "c2": 6,
    "fluent": 5,
    "native": 7,
    "母语": 7,
    "流利": 5,
}
_LANGUAGES = {
    "english": "english",
    "英语": "english",
    "german": "german",
    "deutsch": "german",
    "德语": "german",
    "chinese": "chinese",
    "mandarin": "chinese",
    "中文": "chinese",
    "普通话": "chinese",
    "french": "french",
    "法语": "french",
    "swedish": "swedish",
    "瑞典语": "swedish",
    "spanish": "spanish",
    "西班牙语": "spanish",
    "japanese": "japanese",
    "日语": "japanese",
    "norwegian": "norwegian",
    "挪威语": "norwegian",
}


@dataclass(frozen=True)
class Thresholds:
    pursue: float = 0.7
    consider: float = 0.45
    must_weight: float = 0.8
    covered_overlap: float = 0.5
    partial_overlap: float = 0.25


def match_job(job: Job, index: EvidenceIndex, thresholds: Thresholds | None = None) -> MatchReport:
    limits = thresholds or Thresholds()
    matches = [_match(req, index, limits) for req in job.requirements]
    clear = [m for m in matches if m.status is not Coverage.unclear]
    must = [m for m in clear if m.requirement.kind == "must"]
    plus = [m for m in clear if m.requirement.kind == "plus"]
    if must and plus:
        score = limits.must_weight * _share(must) + (1 - limits.must_weight) * _share(plus)
    else:
        score = _share(must or plus)
    if not clear:
        decision = Decision.consider
    elif score >= limits.pursue:
        decision = Decision.pursue
    elif score >= limits.consider:
        decision = Decision.consider
    else:
        decision = Decision.skip
    return MatchReport(
        decision=decision,
        score=round(score, 3),
        must_covered=sum(m.status is Coverage.covered for m in must),
        must_total=len(must),
        matches=matches,
    )


def _share(matches: list[RequirementMatch]) -> float:
    points = {Coverage.covered: 1.0, Coverage.partial: 0.5, Coverage.gap: 0.0}
    return sum(points[m.status] for m in matches) / len(matches) if matches else 0.0


def _match(req: Requirement, index: EvidenceIndex, limits: Thresholds) -> RequirementMatch:
    parts: list[Coverage] = []
    missing: list[str] = []
    facts: list[str] = []

    if req.skills:
        have = [skill for skill in req.skills if skill in index.skills]
        absent = [skill for skill in req.skills if skill not in index.skills]
        if not have:
            # The posting's skill name may be missing while a fact describes the same work.
            by_words, facts = _by_words(req, index, limits)
            shared = max((len(tokens(req.text) & tokens(index.facts[ref].text)) for ref in facts), default=0)
            if by_words is Coverage.gap or shared < 2:
                parts.append(Coverage.gap)
                facts = []
            else:
                parts.append(Coverage.partial)
            missing += absent
        elif absent and not accepts_any(req.text):
            parts.append(Coverage.partial)
            missing += absent
        else:
            parts.append(Coverage.covered)
        facts += _facts_for(have, req.text, index)

    if years := _YEARS.search(req.text):
        wanted = int(years.group(1))
        owned_years = [index.years(skill) for skill in req.skills if skill in index.skills]
        available = max(owned_years, default=0.0 if req.skills else index.years())
        if available >= wanted:
            parts.append(Coverage.covered)
        else:
            parts.append(Coverage.partial if available >= wanted * 0.6 else Coverage.gap)
            missing.append(f"{years.group(0)} ({available:g})")

    if level := _degree(req.text):
        owned = max(
            (_degree(s.item.title.all) for s in index.scopes.values() if s.item.kind == "education"),
            default=0,
        )
        equivalent = re.search(r"equivalent|同等", req.text, re.I)
        if owned >= level:
            parts.append(Coverage.covered)
        else:
            close = owned == level - 1 and owned > 0
            parts.append(Coverage.partial if close or equivalent else Coverage.gap)
            missing.append(_first(req.text, level))

    for word, name in _LANGUAGES.items():
        if re.search(rf"(?<![a-z]){word}(?![a-z])", req.text, re.I):
            parts.append(_language(req.text, name, index))
            if parts[-1] is not Coverage.covered:
                missing.append(word)

    if not parts:
        status, facts = _by_words(req, index, limits)
        parts.append(Coverage.unclear if status is Coverage.gap else status)

    order = [Coverage.unclear, Coverage.gap, Coverage.partial, Coverage.covered]
    status = min(parts, key=order.index)
    if status is Coverage.gap and any(p is not Coverage.gap for p in parts):
        status = Coverage.partial
    return RequirementMatch(
        requirement=req,
        status=status,
        facts=list(dict.fromkeys(facts))[:3],
        missing=list(dict.fromkeys(missing)),
    )


def _facts_for(skills: list[str], text: str, index: EvidenceIndex) -> list[str]:
    ranked = [
        (len(fact.skills & set(skills)) + overlap(text, fact.text), fact.ref)
        for fact in index.facts.values()
        if fact.skills & set(skills)
    ]
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    if ranked:
        return [ref for _, ref in ranked[:3]]
    return [s.facts[0].ref for s in index.scopes.values() if s.facts and s.skills & set(skills)][:2]


def _by_words(req: Requirement, index: EvidenceIndex, limits: Thresholds) -> tuple[Coverage, list[str]]:
    """Soft requirements have no skill name, so only strong word overlap counts."""
    ranked = sorted(
        ((overlap(req.text, fact.text), fact.ref) for fact in index.facts.values()),
        key=lambda pair: (-pair[0], pair[1]),
    )
    if not ranked or len(tokens(req.text)) < 2:
        return Coverage.gap, []
    best = ranked[0][0]
    chosen = [ref for value, ref in ranked[:2] if value >= limits.partial_overlap]
    if best >= limits.covered_overlap:
        return Coverage.covered, chosen
    return (Coverage.partial, chosen) if best >= limits.partial_overlap else (Coverage.gap, [])


def _degree(text: str) -> int:
    return next((level for level, pattern in _DEGREES if pattern.search(text)), 0)


def _first(text: str, level: int) -> str:
    pattern = next(p for value, p in _DEGREES if value == level)
    match = pattern.search(text)
    return match.group(0) if match else ""


def _language(text: str, name: str, index: EvidenceIndex) -> Coverage:
    owned = 0
    for language in index.profile.languages:
        if _LANGUAGES.get(language.name.lower()) == name:
            owned = max((v for k, v in _CEFR.items() if k in language.level.lower()), default=4)
    if not owned:
        return Coverage.gap
    wanted = max((v for k, v in _CEFR.items() if k in text.lower()), default=4)
    wanted = min(wanted, 6)
    return Coverage.covered if owned >= wanted else Coverage.partial
