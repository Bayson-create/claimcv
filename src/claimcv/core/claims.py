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
from .text import CJK, Number, Span, derived, numbers, overlap, ranges, sentences, stem, tokens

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
    ("award", re.compile(r"\b(?:award(?:ed|s)?|prize)\b|获奖|奖项|荣获", re.I)),
    ("certified", re.compile(r"\b(?:certified|certification|licensed)\b|认证|持证", re.I)),
    (
        "publish",
        re.compile(
            r"\b(?:published (?:my|a|an|the|in|several|\d+|two|three)|peer-reviewed|co-?authored|keynote)\b|"
            r"发表|期刊|主题演讲",
            re.I,
        ),
    ),
    (
        "executive",
        re.compile(
            r"\b(?:director|chief|vice president|VP|CTO|CEO|head of|principal)\b|"
            r"总监|主任|首席|副总|院长|总经理",
            re.I,
        ),
    ),
    ("hire", re.compile(r"\b(?:recruited|hired)\b|招募|招聘了", re.I)),
    ("promoted", re.compile(r"\b(?:promoted|promotion)\b|晋升|升任", re.I)),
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
    r"\b(?:every(?! (?:other |single )?(?:day|week|month|year|quarter|sprint|shift|night|morning|evening)\b)|"
    r"all|entire(?:ly)?|completely|eliminat\w+|never|zero|only one|the first|"
    r"from scratch|from the ground up)\b|"
    r"从零|从无到有|所有|全部|全院|全公司|全校|全国|每一个|彻底|完全|从不|从未|消除|唯一",
    re.I,
)
_NAMED = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z]{2,}[A-Za-z0-9]*|[A-Za-z]+\d+[A-Za-z0-9]*|[A-Z][a-zà-ÿ]+)"
    r"(?:\s+(?:[A-Z][a-zà-ÿ]+|[A-Z]{2,}|University|Institute)){0,3}"
)
# Chinese has no capitals; an organisation is recognised by how its name ends.
_NAMED_ZH = re.compile(
    r"(?:在|于|从|为|加入|就职|任职|毕业)于?(?P<org>[\u4e00-\u9fff]{2,12}?"
    r"(?:医院|大学|公司|集团|学院|银行|诊所|研究院|研究所|中心|科技|中学|小学|学校|协会|基金会|事务所))(?!领域|行业|方面|方向|团队)"
)
_GENERIC_ZH = re.compile(r"^(?:一家|一所|某|该|这|那|本|贵|我|多家|几家|两家|各)")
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
_EXPERIENCE = re.compile(r"experience|\bwork(?:ing|ed)\b|\bhave been\b|经验|从业|工作", re.I)
_WEAK_OVERLAP = 0.34
_LOOSE_OVERLAP = 0.2
_HEAD_OVERLAP = 0.4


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
    names = [n for n in _named_terms(clause) if not _is_acronym(n, context.corpus)]
    skills += [s for s in _declared(clause, context) if s not in skills]
    roles = [(group, match.group(0)) for group, rx in _ROLE_GROUPS if (match := rx.search(clause))]
    boast = _OVERCLAIM.search(clause)
    if speaker == "implicit" and not (quantities or skills or names or roles or boast):
        return None

    finding = _Finding()
    if boast and not re.search(re.escape(boast.group(0)), context.corpus, re.I):
        finding.add(Verdict.blocked, "overclaim", boast.group(0))

    had_quantities = bool(quantities)
    home = _named_scope(clause, context) or _named_scope(sentence, context)
    quantities = _check_experience(clause, quantities, skills, home, context, finding)
    scope = _best_scope(clause, quantities, skills, names, cited, context)
    if (
        home
        and scope
        and home is not scope
        and not cited
        and _belongs_elsewhere(clause, quantities, home, scope)
    ):
        finding.add(Verdict.review, "mixed_sources", pick_name(home))
    _check_numbers(clause, quantities, scope, cited, context, finding)
    _check_ranges(clause, scope, context, finding)
    _check_skills(skills, scope, bool(quantities), cited, context, finding)
    _check_names(clause, names, context, finding)
    _check_chinese_names(clause, context, finding)
    _check_roles(roles, scope, context, finding)
    if (absolute := _ABSOLUTE.search(clause)) and not _ABSOLUTE.search(scope.text if scope else ""):
        finding.add(Verdict.review, "absolute_wording", absolute.group(0))

    links = _links(clause, quantities, skills, scope, cited)
    finding.facts = links
    if finding.verdict is Verdict.verified:
        _check_substance(clause, had_quantities or bool(skills or names or roles), links, context, finding)
    return finding


# ------------------------------------------------------------------- the applicant's side


def pick_name(scope: Scope) -> str:
    name = scope.item.org or scope.item.title
    return name.en or name.zh


def _declared(clause: str, context: _Context) -> list[str]:
    """Skills listed in the profile count even when the built-in vocabulary does not know them."""
    listed = {skill for scope in context.index.scopes.values() for skill in scope.item.skills}
    return sorted(skill for skill in listed if len(skill) > 2 and _mentions(clause, skill))


def _is_acronym(name: str, corpus: str) -> bool:
    """'ICU' is fine when the evidence says 'intensive care unit'."""
    if not re.fullmatch(r"[A-Z]{2,5}", name):
        return False
    return bool(re.search(r"\b" + r"[\s\-]+".join(rf"{c}[a-z]+" for c in name) + r"\b", corpus, re.I))


def _named_scope(clause: str, context: _Context) -> Scope | None:
    """The one item whose employer (or project name) the clause mentions."""
    named = []
    for scope in context.index.scopes.values():
        label = scope.item.org or scope.item.title
        if any(name and _mentions_zh(clause, name) for name in (label.en, label.zh)):
            named.append(scope)
    return named[0] if len(named) == 1 else None


def _mentions_zh(text: str, name: str) -> bool:
    return name in text if CJK.search(name) else _mentions(text, name)


def _belongs_elsewhere(clause: str, quantities: list[Number], home: Scope, other: Scope) -> bool:
    """The clause names one employer but its content is a fact from another one."""

    def fit(scope: Scope) -> float:
        best = 0.0
        for fact in scope.facts:
            hits = sum(any(q.same(n) for n in fact.numbers) for q in quantities)
            best = max(best, hits + overlap(clause, fact.text))
        return best

    return fit(other) > fit(home) + 0.25


def _check_chinese_names(clause: str, context: _Context, finding: _Finding) -> None:
    for match in _NAMED_ZH.finditer(clause):
        name = match.group("org")
        if _GENERIC_ZH.match(name) or name in context.corpus:
            continue
        if any(name[i:] in context.corpus for i in range(1, len(name) - 3)):
            continue
        code = "name_only_in_posting" if name in context.job_text else "name_without_evidence"
        finding.add(Verdict.review, code, name)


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


_TENURE = re.compile(r"\b(?:spent|as an? )|担任|做|前后", re.I)


_SEQUENCE = re.compile(r"\b(?:before|after|then|becoming)\b|之前|之后|随后|转做|转为", re.I)


def _nearest(clause: str, quantity: Number, titled: list[Scope]) -> Scope:
    """'An analyst for five years before becoming a manager': the years belong to the analyst."""

    def distance(scope: Scope) -> int:
        places = [clause.lower().find(t.lower()) for t in (scope.item.title.en, scope.item.title.zh) if t]
        return min(abs(place - quantity.start) for place in places if place >= 0)

    return min(titled, key=distance)


def _check_experience(
    clause: str,
    quantities: list[Number],
    skills: list[str],
    home: Scope | None,
    context: _Context,
    finding: _Finding,
) -> list[Number]:
    """'Five years of Go experience' is computed from dates instead of searched for."""
    index = context.index
    titled = [
        s
        for s in index.scopes.values()
        if any(t and _mentions_zh(clause, t) for t in (s.item.title.en, s.item.title.zh))
    ]
    tenure = bool(home or titled or _EXPERIENCE.search(clause) or _TENURE.search(clause))
    rest = []
    for quantity in quantities:
        years = quantity.value / 31557600
        stated = any(quantity.same(n) for fact in index.facts.values() for n in fact.numbers)
        if quantity.dim != "time" or years < 0.9 or stated or not tenure:
            rest.append(quantity)
            continue
        dated = [skill for skill in skills if skill in index.skills]
        if home and home.item.start:
            available = index.years(items=[home.item.id])
        elif titled:
            chosen = [_nearest(clause, quantity, titled)] if _SEQUENCE.search(clause) else titled
            available = index.years(items=[scope.item.id for scope in chosen])
        else:
            available = min([index.years(skill) for skill in dated] or [index.years()])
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
    everywhere = [
        (fact, n)
        for fact in context.index.facts.values()
        for n in (*fact.numbers, *derived(fact.en), *derived(fact.zh))
    ]
    homes: list[tuple[str, set[str]]] = []
    for quantity in quantities:
        if quantity.dim == "month":
            if quantity.text not in context.corpus:
                finding.add(Verdict.blocked, "number_without_evidence", quantity.text)
            continue
        if quantity.dim == "year":
            if not re.search(rf"\b{int(quantity.value)}\b", context.corpus):
                finding.add(Verdict.blocked, "number_without_evidence", quantity.text)
            continue
        matches = [(fact, n) for fact, n in everywhere if quantity.near(n)]
        if not matches:
            finding.add(Verdict.blocked, "number_without_evidence", quantity.text)
            continue
        if all(any(n.text == text for text in fact.disagrees) for fact, n in matches):
            finding.add(Verdict.review, "languages_disagree", quantity.text)
        homes.append((quantity.text, {fact.item for fact, _ in matches}))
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
    if len(homes) > 1 and not set.intersection(*(items for _, items in homes)):
        origins = [
            f"{text}: {pick_name(next(s for s in context.index.scopes.values() if s.item.id in items))}"
            for text, items in homes
        ]
        finding.add(Verdict.review, "mixed_sources", " / ".join(origins))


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
        up, down = bool(_UP.search(clause)), bool(_DOWN.search(clause))
        if before.dim == after.dim and up != down and (after.value < before.value) is up:
            finding.add(Verdict.blocked, "direction_reversed", f"{before.text} → {after.text}")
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
        if skill not in known and not _mentions(context.corpus, skill) and not _is_job(skill, context):
            code = (
                "skill_only_in_posting" if skill in skill_names(context.job_text) else "skill_without_evidence"
            )
            finding.add(Verdict.blocked, code, skill)
        elif scope and skill not in scope.skills and (has_numbers or cited):
            finding.add(Verdict.review, "mixed_sources", skill)


def _is_job(skill: str, context: _Context) -> bool:
    """A product manager may claim product management, a data analyst data analysis."""
    titles = " ".join(scope.item.title.all for scope in context.index.scopes.values()).lower().split()
    words = [word[:5].lower() for word in skill.split()]
    return len(words) > 1 and all(any(title.startswith(word) for title in titles) for word in words)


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


def _not_an_employer(name: str, clause: str, context: _Context) -> bool:
    """'Google Sheets' in the evidence says nothing about a job at Google."""
    if re.search(r"\d", name) or not re.search(
        rf"(?:\bat|\bjoined|在|加入|就职于)\s*{re.escape(name)}", clause, re.I
    ):
        return False
    items = [scope.item for scope in context.index.scopes.values()]
    places = " ".join(
        [*(i.org.all for i in items if i.org), *(i.title.all for i in items), context.index.profile.location]
    )
    return not _mentions(places, name)


def _check_names(clause: str, names: list[str], context: _Context, finding: _Finding) -> None:
    addressee = f"{context.job.org} {context.job.title} {context.job.location}" if context.job else ""
    for name in names:
        words = [w for w in name.split() if w.lower() not in _COMMON]
        if _mentions(context.corpus, name) and _not_an_employer(name, clause, context):
            finding.add(Verdict.review, "name_without_evidence", name)
            continue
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
        # Job titles, employers and degrees are evidence too, although they are not numbered facts.
        known = max((overlap(clause, scope.text) for scope in context.index.scopes.values()), default=0)
        if not has_atoms and known < _HEAD_OVERLAP:
            finding.add(Verdict.review, "nothing_to_check")
        return
    if has_atoms and _OWNS.search(clause) and len(tokens(_without_skills(clause))) <= _SHORT:
        return  # "I have used Kafka" is fully covered by the skill check
    share = overlap(clause, evidence + " " + context.index.scopes[links[0].split(".")[0]].text)
    loose = _LOOSE_OVERLAP / 2 if CJK.search(clause) else _LOOSE_OVERLAP
    if share < (loose if has_atoms else _WEAK_OVERLAP) and len(tokens(clause)) >= 3:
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
