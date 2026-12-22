"""Write a letter and a CV without a model, using the applicant's own facts verbatim."""

from __future__ import annotations

import re

from .evidence import EvidenceIndex
from .models import Coverage, Item, Job, Lang, MatchReport, RequirementMatch
from .text import is_chinese

_SOFT = {"Mentoring", "Agile", "Stakeholder management"}
_ASKS: dict[Lang, tuple[str, str, str]] = {
    "en": ("Your posting asks for “{need}”.", "You also look for “{need}”.", "You mention “{need}” as well."),
    "zh": ("贵方需要「{need}」。", "贵方还看重「{need}」。", "贵方也提到「{need}」。"),
}
_VERB = re.compile(r"^[A-Z][a-z]+(?:ed|t|lt|ote|ew|an|d|e)\b")


def pick_language(job: Job) -> Lang:
    return "zh" if is_chinese(job.text) else "en"


def _as_clause(fact: str) -> str:
    """'Cut latency by 30%.' → 'I cut latency by 30%'. Anything else is quoted as it stands."""
    fact = fact.strip().rstrip(".。")
    if _VERB.match(fact):
        return "I " + fact[0].lower() + fact[1:]
    return fact


def _need(match: RequirementMatch, lang: Lang) -> str:
    text = match.requirement.text.strip().rstrip(".。;；")
    if len(text) > 110:
        text = "、".join(match.requirement.skills) if lang == "zh" else ", ".join(match.requirement.skills)
    return text or match.requirement.text[:110]


def _strongest(report: MatchReport, index: EvidenceIndex, limit: int = 3) -> list[tuple[RequirementMatch, str]]:
    """Requirements with evidence, using each fact at most once and hard requirements first."""
    order = {Coverage.covered: 0, Coverage.partial: 1, Coverage.gap: 2}
    ranked = sorted(
        (m for m in report.matches if m.facts and m.status is not Coverage.gap),
        key=lambda m: (order[m.status], m.requirement.kind == "plus"),
    )
    used: set[str] = set()
    chosen = []
    for match in ranked:
        wanted = set(match.requirement.skills)
        fact = next(
            (
                ref
                for ref in match.facts
                if ref not in used and (not wanted or wanted & index.facts[ref].skills)
            ),
            None,
        )
        if fact and index.scopes[index.facts[fact].item].item.kind != "education":
            used.add(fact)
            chosen.append((match, fact))
        if len(chosen) == limit:
            break
    return chosen


def _fact_text(ref: str, index: EvidenceIndex, lang: Lang) -> str:
    item_id, position = ref.rsplit(".", 1)
    return index.scopes[item_id].item.facts[int(position) - 1].get(lang)


def _listed(names: list[str], lang: Lang) -> str:
    if len(names) == 1:
        return names[0]
    if lang == "zh":
        return f"{'、'.join(names[:-1])} 和 {names[-1]}"
    return f"{', '.join(names[:-1])} and {names[-1]}"


def compose_letter(job: Job, report: MatchReport, index: EvidenceIndex, lang: Lang) -> str:
    chosen = _strongest(report, index)
    skills = [s for match, _ in chosen for s in match.requirement.skills]
    covered = [s for s in dict.fromkeys(skills) if s in index.skills and s not in _SOFT][:4]
    write = _letter_zh if lang == "zh" else _letter_en
    return "\n\n".join(write(job, chosen, covered, index)) + "\n"


def _place(ref: str, index: EvidenceIndex, lang: Lang) -> str:
    item = index.scopes[index.facts[ref].item].item
    return (item.org or item.title).get(lang)


def _letter_zh(
    job: Job, chosen: list[tuple[RequirementMatch, str]], covered: list[str], index: EvidenceIndex
) -> list[str]:
    org = job.org or "贵公司"
    lead = f"{org}正在招聘「{job.title}」。"
    if covered:
        lead += f"我用过 {_listed(covered, 'zh')}。下面每一条都可以核对。"
    blocks = [f"尊敬的{org}招聘团队：", lead]
    for (match, ref), ask in zip(chosen, _ASKS["zh"], strict=False):
        fact = _fact_text(ref, index, "zh").rstrip("。")
        need = ask.format(need=_need(match, "zh"))
        blocks.append(f"{need}在{_place(ref, index, 'zh')}，我的相关经历是：{fact}。[[{ref}]]")
    return [*blocks, "期待有机会向您说明以上每一条的来源。", f"此致\n敬礼\n{index.profile.name}"]


def _letter_en(
    job: Job, chosen: list[tuple[RequirementMatch, str]], covered: list[str], index: EvidenceIndex
) -> list[str]:
    org = job.org or "your team"
    lead = f"{org[0].upper()}{org[1:]} is filling the role of {job.title}."
    if covered:
        lead += f" I bring hands-on work with {_listed(covered, 'en')}, and each example below can be checked."
    blocks = [f"Dear {job.org + ' ' if job.org else ''}hiring team,", lead]
    for (match, ref), ask in zip(chosen, _ASKS["en"], strict=False):
        clause = _as_clause(_fact_text(ref, index, "en"))
        place = _place(ref, index, "en")
        example = f"At {place}, {clause}" if clause.startswith("I ") else f"From my work at {place}: {clause}"
        blocks.append(f"{ask.format(need=_need(match, 'en'))} {example}. [[{ref}]]")
    closing = "I would be glad to walk you through the source of any of these examples."
    return [*blocks, closing, f"Kind regards,\n{index.profile.name}"]


def _dates(item: Item, lang: Lang) -> str:
    present = "至今" if lang == "zh" else "present"
    values = [present if v == "present" else v for v in (item.start, item.end) if v]
    return " – ".join(values)


_HEADINGS: dict[str, dict[Lang, str]] = {
    "work": {"en": "Experience", "zh": "工作经历"},
    "project": {"en": "Projects", "zh": "项目经历"},
    "education": {"en": "Education", "zh": "教育背景"},
    "other": {"en": "Other", "zh": "其他"},
    "skills": {"en": "Skills", "zh": "技能"},
    "languages": {"en": "Languages", "zh": "语言"},
}


def compose_cv(job: Job, report: MatchReport, index: EvidenceIndex, lang: Lang) -> str:
    """Facts that answer the posting come first. Nothing is rephrased."""
    weight = {
        ref: position
        for position, ref in enumerate(dict.fromkeys(ref for match in report.matches for ref in match.facts))
    }
    profile = index.profile
    contact = " · ".join(p for p in (profile.location, profile.email, profile.phone, *profile.links) if p)
    lines = [f"# {profile.name}", contact, ""]
    asked = [s for m in report.matches for s in m.requirement.skills if s in index.skills]
    skills = list(dict.fromkeys([*asked, *sorted(index.skills)]))
    if skills:
        lines += [
            f"## {_HEADINGS['skills'][lang]}",
            ("、" if lang == "zh" else ", ").join(skills[:18]),
            "",
        ]
    for kind in ("work", "project", "education", "other"):
        scopes = [s for s in index.scopes.values() if s.item.kind == kind]
        if not scopes:
            continue
        lines += [f"## {_HEADINGS[kind][lang]}", ""]
        for scope in scopes:
            item = scope.item
            org = f", {item.org.get(lang)}" if item.org else ""
            lines += [f"### {item.title.get(lang)}{org}", _dates(item, lang)]
            ranked = sorted(scope.facts, key=lambda f: weight.get(f.ref, len(weight)))
            lines += [f"- {_fact_text(fact.ref, index, lang)}" for fact in ranked]
            lines.append("")
    if profile.languages:
        names = [f"{lang_.name} ({lang_.level})" if lang_.level else lang_.name for lang_ in profile.languages]
        lines += [f"## {_HEADINGS['languages'][lang]}", ", ".join(names), ""]
    return "\n".join(lines).strip() + "\n"
