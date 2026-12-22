"""Domain types shared by every layer."""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Lang = Literal["en", "zh"]
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Text(Strict):
    """The same statement in one or two languages."""

    en: str = ""
    zh: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_string(cls, value: Any) -> Any:
        if isinstance(value, str):
            return {"zh": value} if re.search(r"[\u4e00-\u9fff]", value) else {"en": value}
        return value

    @model_validator(mode="after")
    def _not_empty(self) -> Text:
        if not self.en and not self.zh:
            raise ValueError("text must not be empty")
        return self

    def get(self, lang: Lang) -> str:
        return (self.zh or self.en) if lang == "zh" else (self.en or self.zh)

    @property
    def all(self) -> str:
        return " ".join(part for part in (self.en, self.zh) if part)


class Item(Strict):
    """One job, project or degree, with the facts that can be proven about it."""

    id: str
    kind: Literal["work", "project", "education", "other"] = "work"
    title: Text
    org: Text | None = None
    start: str | None = None
    end: str | None = None
    skills: list[str] = Field(default_factory=list)
    facts: list[Text] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _valid_id(cls, value: str) -> str:
        if not _ID.match(value):
            raise ValueError("id must be lowercase letters, digits and hyphens")
        return value

    @field_validator("start", "end", mode="before")
    @classmethod
    def _valid_month(cls, value: Any) -> Any:
        if value is None or value == "present":
            return value
        if not _MONTH.match(str(value)):
            raise ValueError("dates must be YYYY-MM or present")
        return str(value)


class Language(Strict):
    name: str
    level: str = ""


class Profile(Strict):
    name: str
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    items: list[Item] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> Profile:
        ids = [item.id for item in self.items]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"duplicate item id: {', '.join(duplicates)}")
        return self


class Requirement(Strict):
    id: str
    text: str
    kind: Literal["must", "plus"]
    skills: list[str] = Field(default_factory=list)


class Job(Strict):
    title: str
    org: str = ""
    location: str = ""
    url: str = ""
    text: str
    requirements: list[Requirement] = Field(default_factory=list)


class Coverage(str, Enum):
    covered = "covered"
    partial = "partial"
    gap = "gap"
    unclear = "unclear"  # nothing in the requirement can be compared with facts


class RequirementMatch(Strict):
    requirement: Requirement
    status: Coverage
    facts: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class Decision(str, Enum):
    pursue = "pursue"
    consider = "consider"
    skip = "skip"


class MatchReport(Strict):
    decision: Decision
    score: float
    must_covered: int
    must_total: int
    matches: list[RequirementMatch]


class Verdict(str, Enum):
    verified = "verified"
    review = "review"
    blocked = "blocked"
    neutral = "neutral"


class Reason(Strict):
    """Why a sentence got its verdict. `code` maps to a message in both locales."""

    code: str
    value: str = ""


class Claim(Strict):
    start: int
    end: int
    text: str
    verdict: Verdict
    reasons: list[Reason] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)


class Note(Strict):
    """A writing-quality remark about the whole letter or one paragraph."""

    code: str
    value: str = ""
    limit: str = ""


class CheckReport(Strict):
    claims: list[Claim]
    notes: list[Note]
    verified: int
    review: int
    blocked: int

    @property
    def clean(self) -> bool:
        return self.blocked == 0
