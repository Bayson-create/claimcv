"""The claim checker: does the evidence support what this sentence says about the applicant?

The checker never asks a model. It extracts checkable atoms (quantities, skills, names, role
words) from each clause and looks for them in the evidence. Its answer is one of:

    verified   every atom was found, and found together
    review     a person should look: atoms come from different places, or there is nothing to check
    blocked    at least one atom has no evidence at all, or contradicts it
    neutral    not a claim about the applicant (greetings, sentences about the employer)

It checks support, not truth. A false fact in the evidence stays false.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from .evidence import EvidenceIndex, Fact, Scope, refs_in, strip_refs
from .models import Claim, Job, Reason, Verdict
from .skills import find_skills, skill_names
from .text import CJK, Number, Span, numbers, overlap, ranges, sentences, stem, tokens

_SELF = re.compile(r"\b(?:I|I'm|I’m|I've|I’ve|my|me|mine|myself|we|our)\b|我|本人|笔者", re.I)
_EMPLOYER = re.compile(r"\b(?:you|your|yours)\b|贵|你们|您", re.I)
_FRAME = re.compile(
    r"^\s*(?:dear\b|re:|subject:|hello\b|hi\b|sincerely|kind regards|best regards|yours\b|regards|"
    r"thank you|I (?:would|'d|’d) be (?:glad|happy|pleased) to|I look forward|"
    r"尊敬的|主题|应聘|此致|敬礼|您好|谢谢|感谢|如果方便|期待|下面每一条)",
    re.I,
)
_CLAUSE = re.compile(
    r"[;；]\s*|(?:,\s*|\s+)(?:and|but|so|which means|while)\s+(?=(?:I|my|you|your|the team)\b)|"
    r"[，,]\s*(?=(?:我|贵|因此贵|您|你们))",
    re.I,
)
_HONEST_GAP = re.compile(
    r"\b(?:have not|haven't|haven’t|not yet|no (?:hands-on |prior )?experience|new to|"
    r"would like to learn|want to learn|keen to learn|eager to learn|am learning)\b|"
    r"尚未|还没有|没有[^，。]{0,8}经验|希望学习|正在学习",
    re.I,
)
_ROLE_GROUPS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "lead",
        re.compile(
            r"\b(?:led|leading|lead(?=\s+(?:a|the|an)\b)|managed|managing|headed|directed|"
            r"supervised|spearheaded)\b|带领|领导|主导|管理(?=[^员系平]{0,6}(?:团队|人|小组))",
            re.I,
        ),
    ),
    ("found", re.compile(r"\b(?:founded|co-?founded|founder)\b|创立|创办|联合创始", re.I)),
    ("sole", re.compile(r"\b(?:sole|solely|single-?handedly|on my own|alone)\b|独立|独自", re.I)),
    ("invent", re.compile(r"\b(?:invented|pioneered|patented|first ever)\b|发明|首创|专利", re.I)),
    ("award", re.compile(r"\b(?:award(?:ed|s)?|prize|won)\b|获奖|奖项|荣获", re.I)),
    ("certified", re.compile(r"\b(?:certified|certification|licensed)\b|认证|持证", re.I)),
    (
        "degree",
        re.compile(r"\b(?:Ph\.?D|doctorate|doctoral|MSc|M\.Sc|master'?s|MBA)\b|博士|硕士", re.I),
    ),
)
_OVERCLAIM = re.compile(
    r"\b(?:world-class|unmatched|unparalleled|unrivalled|best-in-class|the best|leading expert|"
    r"expert|guru|ninja|rockstar|flawless(?:ly)?|perfect(?:ly)?|always|never failed|guaranteed?)\b|"
    r"精通|顶尖|顶级|一流|专家|完美|无与伦比|从未失败|保证",
    re.I,
)
_OWNS = re.compile(
    r"\b(?:used|worked with|hands-on|experience with|experienced in|familiar with)\b|用过|使用过|熟悉|接触过",
    re.I,
)
_SHORT = 3
_ABSOLUTE = re.compile(
    r"\b(?:every|all|entire(?:ly)?|completely|eliminat\w+|never|zero|only one|the first)\b|"
    r"所有|全部|每一个|彻底|完全|从不|从未|消除|唯一",
    re.I,
)
_NAMED = re.compile(
    r"\b(?:[A-Z][a-z]+[A-Z]\w*|[A-Z]{2,}[a-z]?\w*|[A-Za-z]+\d+\w*|[A-Z][a-zà-ÿ]+)"
    r"(?:\s+(?:[A-Z][a-zà-ÿ]+|[A-Z]{2,}|University|Institute)){0,3}"
)
_COMMON = frozenset(
    [
        "i",
        "a",
        "the",
        "an",
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "cv",
        "it",
        "ok",
        "re",
        "dear",
        "at",
        "in",
        "on",
        "my",
        "your",
        "our",
        "his",
        "her",
        "their",
        "this",
        "that",
        "these",
        "those",
        "since",
        "during",
        "as",
        "with",
        "from",
        "for",
        "to",
        "and",
        "or",
        "but",
        "so",
        "when",
        "while",
        "after",
        "before",
        "both",
        "each",
        "today",
        "currently",
        "previously",
        "there",
        "here",
        "by",
        "using",
        "because",
        "most",
        "what",
        "how",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
    ]
)
_EXPERIENCE = re.compile(r"experience|working with|经验|从业|工作", re.I)
_WEAK_OVERLAP = 0.34
_LOOSE_OVERLAP = 0.2


@dataclass
class _Finding:
    verdict: Verdict = Verdict.verified
    reasons: list[Reason] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)

    def add(self, verdict: Verdict, code: str, value: str = "") -> None:
        reason = Reason(code=code, value=value)
        if reason not in self.reasons:
            self.reasons.append(reason)
        if _RANK[verdict] > _RANK[self.verdict]:
            self.verdict = verdict


_RANK = {Verdict.neutral: 0, Verdict.verified: 1, Verdict.review: 2, Verdict.blocked: 3}


@dataclass(frozen=True)
class _Context:
    index: EvidenceIndex
    job: Job | None
    corpus: str
    job_text: str

    @classmethod
    def build(cls, index: EvidenceIndex, job: Job | None) -> _Context:
        job_text = " ".join((job.title, job.org, job.location, job.text)) if job else ""
        return cls(index, job, index.text, job_text)


def check_claims(text: str, index: EvidenceIndex, job: Job | None = None) -> list[Claim]:
    """Check every sentence. Offsets refer to `text` exactly as passed in."""
    context = _Context.build(index, job)
    return [_check_sentence(span, context) for span in sentences(text)]


def _check_sentence(span: Span, context: _Context) -> Claim:
    refs = refs_in(span.text)
    plain = strip_refs(span.text)
    total = _Finding(verdict=Verdict.neutral)
    if _is_layout(plain, context) and not refs:
        return Claim(start=span.start, end=span.end, text=plain, verdict=Verdict.neutral)
    unknown = [ref for ref in refs if ref not in context.index.facts]
    for ref in unknown:
        total.add(Verdict.blocked, "unknown_reference", ref)
    cited = [context.index.facts[ref] for ref in refs if ref in context.index.facts]
    for clause in _clauses(plain):
        finding = _check_clause(clause, plain, cited, context)
        if finding is None:
            continue
        if _RANK[finding.verdict] > _RANK[total.verdict]:
            total.verdict = finding.verdict
        total.reasons += [r for r in finding.reasons if r not in total.reasons]
        total.facts += [f for f in finding.facts if f not in total.facts]
    return Claim(
        start=span.start,
        end=span.end,
        text=plain,
        verdict=total.verdict,
        reasons=total.reasons,
        facts=total.facts,
    )


def _is_layout(sentence: str, context: _Context) -> bool:
    """Headings, greetings, the applicant's own name and the contact line make no claim."""
    profile = context.index.profile
    return bool(
        re.match(r"#{1,2}\s", sentence)
        or _FRAME.match(sentence)
        or sentence.strip() == profile.name
        or (profile.email and profile.email in sentence)
    )


def _clauses(sentence: str) -> list[str]:
    parts, start = [], 0
    for match in _CLAUSE.finditer(sentence):
        parts.append(sentence[start : match.start()])
        start = match.end()
    parts.append(sentence[start:])
    return [part.strip() for part in parts if part.strip()]


def _speaker(clause: str, context: _Context) -> str:
    if _FRAME.match(clause):
        return "frame"
    if _SELF.search(clause):
        return "self"
    org = context.job.org if context.job else ""
    if _EMPLOYER.search(clause) or (org and org.lower() in clause.lower()):
        return "employer"
    return "implicit"


def _check_clause(clause: str, sentence: str, cited: list[Fact], context: _Context) -> _Finding | None:
    speaker = _speaker(clause, context)
    if speaker == "frame":
        return None
    if speaker == "employer":
        return _check_employer(clause, context)
    if _HONEST_GAP.search(clause):
        return None
    quantities = numbers(clause)
    skills = list(dict.fromkeys(name for name, _, _ in find_skills(clause)))
    names = _named_terms(clause)
    roles = [(group, match.group(0)) for group, rx in _ROLE_GROUPS if (match := rx.search(clause))]
    boast = _OVERCLAIM.search(clause)
    if speaker == "implicit" and not (quantities or skills or names or roles or boast):
        return None

    finding = _Finding()
    if boast and not re.search(re.escape(boast.group(0)), context.corpus, re.I):
        finding.add(Verdict.blocked, "overclaim", boast.group(0))

    had_quantities = bool(quantities)
    quantities = _check_experience(clause, quantities, skills, context, finding)
    scope = _best_scope(clause, quantities, skills, names, cited, context)
    _check_numbers(clause, quantities, scope, cited, context, finding)
    _check_ranges(clause, scope, context, finding)
    _check_skills(skills, scope, bool(quantities), cited, context, finding)
    _check_names(names, context, finding)
    _check_roles(roles, scope, context, finding)
    if (absolute := _ABSOLUTE.search(clause)) and not _ABSOLUTE.search(scope.text if scope else ""):
        finding.add(Verdict.review, "absolute_wording", absolute.group(0))

    links = _links(clause, quantities, skills, scope, cited)
    finding.facts = links
    if finding.verdict is Verdict.verified:
        _check_substance(clause, had_quantities or bool(skills or names or roles), links, context, finding)
    return finding


# ------------------------------------------------------------------- the applicant's side


def _best_scope(
    clause: str,
    quantities: list[Number],
    skills: list[str],
    names: list[str],
    cited: list[Fact],
    context: _Context,
) -> Scope | None:
    """The item this clause is most likely about."""
    if cited:
        return context.index.scopes[cited[0].item]
    best: tuple[float, Scope] | None = None
    for scope in context.index.scopes.values():
        in_facts = [n for fact in scope.facts for n in fact.numbers]
        hits = sum(any(q.same(n) for n in in_facts) for q in quantities) * 2.0
        hits += sum(skill in scope.skills for skill in skills)
        hits += sum(_mentions(scope.text, name) for name in names) * 2.0
        value = hits + overlap(clause, scope.text)
        if best is None or value > best[0]:
            best = (value, scope)
    return best[1] if best and best[0] > 0 else None


def _check_experience(
    clause: str,
    quantities: list[Number],
    skills: list[str],
    context: _Context,
    finding: _Finding,
) -> list[Number]:
    """'Five years of Go experience' is computed from dates instead of searched for."""
    rest = []
    for quantity in quantities:
        years = quantity.value / 31557600
        if quantity.dim != "time" or years < 0.9 or not _EXPERIENCE.search(clause):
            rest.append(quantity)
            continue
        available = min([context.index.years(skill) for skill in skills] or [context.index.years()])
        if years > available + 0.1:
            finding.add(Verdict.blocked, "experience_too_long", f"{quantity.text} > {available:g}")
    return rest


def _check_numbers(
    clause: str,
    quantities: list[Number],
    scope: Scope | None,
    cited: list[Fact],
    context: _Context,
    finding: _Finding,
) -> None:
    everywhere = [(fact, n) for fact in context.index.facts.values() for n in fact.numbers]
    homes: list[set[str]] = []
    for quantity in quantities:
        if quantity.dim == "month":
            if quantity.text not in context.corpus:
                finding.add(Verdict.blocked, "number_without_evidence", quantity.text)
            continue
        if quantity.dim == "year":
            if not re.search(rf"\b{int(quantity.value)}\b", context.corpus):
                finding.add(Verdict.blocked, "number_without_evidence", quantity.text)
            continue
        matches = [(fact, n) for fact, n in everywhere if quantity.same(n)]
        if not matches:
            finding.add(Verdict.blocked, "number_without_evidence", quantity.text)
            continue
        homes.append({fact.item for fact, _ in matches})
        if cited and not any(fact in cited for fact, _ in matches):
            finding.add(Verdict.review, "not_in_cited_fact", quantity.text)
        if quantity.bounded and not any(n.bounded for _, n in matches):
            finding.add(Verdict.review, "bound_added", quantity.text)
        if quantity.dim == "" and quantity.context:
            contexts = [n.context for _, n in matches]
            if all(c and not (c & quantity.context) for c in contexts):
                same_script = any(
                    bool(CJK.search("".join(c))) == bool(CJK.search("".join(quantity.context)))
                    for c in contexts
                )
                if same_script:
                    finding.add(Verdict.review, "number_counts_something_else", quantity.text)
        if quantity.dim == "%" and _flips(clause, [fact.text for fact, _ in matches]):
            finding.add(Verdict.blocked, "direction_reversed", quantity.text)
    if len(homes) > 1 and not set.intersection(*homes):
        finding.add(Verdict.review, "mixed_sources")


_UP = re.compile(r"\b(?:increas|rais|grew|grow|improv|boost|gain|higher|more)\w*|提高|提升|增长|增加", re.I)
_DOWN = re.compile(
    r"\b(?:reduc|cut|decreas|lower|drop|shorten|sav|fewer|less|shrink|shrank)\w*|降低|减少|缩短|节省|下降",
    re.I,
)
_FREE = re.compile(r"\b(?:improv|gain|boost)\w*|提升|改善", re.I)


def _flips(clause: str, evidence: Iterable[str]) -> bool:
    """'raised costs 30%' against 'reduced costs 30%'. 'Improved' fits both directions."""
    if _FREE.search(clause):
        return False
    up, down = bool(_UP.search(clause)), bool(_DOWN.search(clause))
    if up == down:
        return False
    against, along = (_DOWN, _UP) if up else (_UP, _DOWN)
    return all(against.search(text) and not along.search(text) for text in evidence)


def _check_ranges(clause: str, scope: Scope | None, context: _Context, finding: _Finding) -> None:
    for before, after in ranges(clause):
        for fact in context.index.facts.values():
            for old, new in ranges(fact.text):
                if before.same(new) and after.same(old) and not before.same(after):
                    finding.add(Verdict.blocked, "direction_reversed", f"{before.text} → {after.text}")


def _check_skills(
    skills: list[str],
    scope: Scope | None,
    has_numbers: bool,
    cited: list[Fact],
    context: _Context,
    finding: _Finding,
) -> None:
    known = context.index.skills
    for skill in skills:
        if skill not in known and not _mentions(context.corpus, skill):
            code = (
                "skill_only_in_posting" if skill in skill_names(context.job_text) else "skill_without_evidence"
            )
            finding.add(Verdict.blocked, code, skill)
        elif scope and skill not in scope.skills and (has_numbers or cited):
            finding.add(Verdict.review, "mixed_sources", skill)


def _named_terms(clause: str) -> list[str]:
    skills = [(start, end) for _, start, end in find_skills(clause)]
    found = []
    for match in _NAMED.finditer(clause):
        term, start = match.group(0), match.start()
        words = term.split()
        while words and words[0].lower() in _COMMON:
            start += len(words[0]) + 1
            words = words[1:]
        term = " ".join(words)
        if not term or any(s < start + len(term) and start < e for s, e in skills):
            continue
        first_word = not clause[:start].strip(" \"'“”-•*")
        plain_word = len(words) == 1 and re.fullmatch(r"[A-Z][a-zà-ÿ]+", term)
        if first_word and plain_word:
            continue
        found.append(term)
    return list(dict.fromkeys(found))


def _mentions(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.I))


def _check_names(names: list[str], context: _Context, finding: _Finding) -> None:
    addressee = f"{context.job.org} {context.job.title} {context.job.location}" if context.job else ""
    for name in names:
        words = [w for w in name.split() if w.lower() not in _COMMON]
        if _mentions(context.corpus, name) or all(_mentions(context.corpus, w) for w in words):
            continue
        if all(_mentions(addressee, word) for word in words):
            continue
        code = "name_only_in_posting" if _mentions(context.job_text, name) else "name_without_evidence"
        finding.add(Verdict.blocked, code, name)


def _check_roles(
    roles: list[tuple[str, str]], scope: Scope | None, context: _Context, finding: _Finding
) -> None:
    patterns = dict(_ROLE_GROUPS)
    for group, word in roles:
        if scope and patterns[group].search(scope.text):
            continue
        if patterns[group].search(context.corpus):
            finding.add(Verdict.review, "role_from_elsewhere", word)
        else:
            finding.add(Verdict.blocked, "role_without_evidence", word)


def _links(
    clause: str,
    quantities: list[Number],
    skills: list[str],
    scope: Scope | None,
    cited: list[Fact],
) -> list[str]:
    if cited:
        return [fact.ref for fact in cited]
    if scope is None:
        return []
    ranked = []
    for fact in scope.facts:
        value = 2.0 * sum(any(q.same(n) for n in fact.numbers) for q in quantities)
        value += sum(skill in fact.skills for skill in skills)
        value += overlap(clause, fact.text)
        if value >= _WEAK_OVERLAP:
            ranked.append((value, fact.ref))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    return [ref for _, ref in ranked[:2]]


def _without_skills(clause: str) -> str:
    for _, start, end in sorted(find_skills(clause), key=lambda s: -s[1]):
        clause = clause[:start] + " " + clause[end:]
    return clause


def _check_substance(
    clause: str, has_atoms: bool, links: list[str], context: _Context, finding: _Finding
) -> None:
    """Atoms may all exist while the sentence says something the evidence does not."""
    evidence = " ".join(context.index.facts[ref].text for ref in links)
    if not evidence:
        if not has_atoms:
            finding.add(Verdict.review, "nothing_to_check")
        return
    if has_atoms and _OWNS.search(clause) and len(tokens(_without_skills(clause))) <= _SHORT:
        return  # "I have used Kafka" is fully covered by the skill check
    share = overlap(clause, evidence + " " + context.index.scopes[links[0].split(".")[0]].text)
    if share < (_LOOSE_OVERLAP if has_atoms else _WEAK_OVERLAP) and len(tokens(clause)) >= 3:
        finding.add(Verdict.review, "loosely_supported")


# ------------------------------------------------------------------- the employer's side


def _check_employer(clause: str, context: _Context) -> _Finding | None:
    """Statements about the employer are only checked against the posting."""
    if not context.job:
        return None
    finding = _Finding(verdict=Verdict.neutral)
    posted = numbers(context.job_text)
    known = f"{context.job_text} {context.corpus}"
    evidence = [n for fact in context.index.facts.values() for n in fact.numbers]
    for quantity in numbers(clause):
        if not any(quantity.same(n) for n in [*posted, *evidence]):
            finding.add(Verdict.review, "not_in_posting", quantity.text)
    for name in _named_terms(clause):
        if not _mentions(known, name) and not all(_mentions(known, w) for w in name.split()):
            finding.add(Verdict.review, "not_in_posting", name)
    for skill in {name for name, _, _ in find_skills(clause)}:
        if skill not in skill_names(known) and stem(skill) not in tokens(known):
            finding.add(Verdict.review, "not_in_posting", skill)
    return finding if finding.reasons else None
