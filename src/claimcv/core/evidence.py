"""An index over the profile: every fact gets a stable reference such as `tidewatch.2`."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Item, Profile
from .skills import skill_names
from .text import Number, numbers

_REF = re.compile(r"\s*\[\[([a-z0-9][a-z0-9-]*\.\d+(?:\s*,\s*[a-z0-9][a-z0-9-]*\.\d+)*)\]\]")


@dataclass(frozen=True)
class Fact:
    ref: str
    item: str
    text: str
    en: str
    zh: str
    skills: frozenset[str]
    numbers: tuple[Number, ...]

    @property
    def disagrees(self) -> tuple[str, ...]:
        """Figures that only one language of the fact states. One of the two was not updated."""
        en, zh = ([n for n in numbers(text) if re.search(r"\d", n.text)] for text in (self.en, self.zh))
        if not en or not zh:
            return ()
        alone = [
            n
            for one, other in ((en, self.zh), (zh, self.en))
            for n in one
            if not any(n.near(m) for m in numbers(other))
        ]
        return tuple(n.text for n in alone)


@dataclass(frozen=True)
class Scope:
    """An item with everything that may be said about it."""

    item: Item
    text: str
    skills: frozenset[str]
    facts: tuple[Fact, ...]


def months_between(start: str, end: str) -> int:
    (y1, m1), (y2, m2) = (tuple(map(int, value.split("-"))) for value in (start, end))
    return (y2 - y1) * 12 + (m2 - m1) + 1


def _resolve(value: str | None, today: str) -> str | None:
    return today if value == "present" else value


@dataclass
class EvidenceIndex:
    """`today` (YYYY-MM) is passed in, so results never depend on a hidden clock."""

    profile: Profile
    today: str
    scopes: dict[str, Scope] = field(init=False)
    facts: dict[str, Fact] = field(init=False)

    def __post_init__(self) -> None:
        self.scopes, self.facts = {}, {}
        for item in self.profile.items:
            facts = tuple(
                Fact(
                    ref=f"{item.id}.{position}",
                    item=item.id,
                    text=fact.all,
                    en=fact.en,
                    zh=fact.zh,
                    skills=frozenset(skill_names(fact.all)),
                    numbers=tuple(numbers(fact.en) + numbers(fact.zh)),
                )
                for position, fact in enumerate(item.facts, start=1)
            )
            head = " ".join(
                part
                for part in (
                    item.title.all,
                    item.org.all if item.org else "",
                    item.start or "",
                    item.end or "",
                    " ".join(item.skills),
                )
                if part
            )
            text = " ".join([head, *(fact.text for fact in facts)])
            self.scopes[item.id] = Scope(
                item, text, frozenset(skill_names(text)) | frozenset(item.skills), facts
            )
            self.facts.update({fact.ref: fact for fact in facts})

    @property
    def skills(self) -> set[str]:
        return {skill for scope in self.scopes.values() for skill in scope.skills}

    @property
    def text(self) -> str:
        profile = self.profile
        languages = " ".join(f"{lang.name} {lang.level}" for lang in profile.languages)
        parts = [profile.name, profile.location, " ".join(profile.links), languages]
        return " ".join([*parts, *(scope.text for scope in self.scopes.values())])

    def years(self, skill: str | None = None, items: list[str] | None = None) -> float:
        """Calendar years of work, counting overlapping jobs once."""
        covered: set[int] = set()
        for scope in self.scopes.values():
            entry = scope.item
            if not entry.start or (skill and skill not in scope.skills):
                continue
            if (entry.id not in items) if items else (entry.kind != "work"):
                continue
            end = _resolve(entry.end, self.today) or entry.start
            year, month = map(int, entry.start.split("-"))
            first = year * 12 + month
            covered.update(range(first, first + max(0, months_between(entry.start, end))))
        return round(len(covered) / 12, 1)


def strip_refs(text: str) -> str:
    return _REF.sub("", text)


def refs_in(text: str) -> list[str]:
    return [ref.strip() for match in _REF.finditer(text) for ref in match.group(1).split(",")]
