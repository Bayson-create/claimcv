"""Read a profile from YAML, or convert a JSON Resume file."""

from __future__ import annotations

import json
import re
from typing import Any

import yaml
from pydantic import ValidationError

from .core.models import Profile

MAX_PROFILE = 400_000


class ProfileError(ValueError):
    """`line` and `detail` point at the first problem."""

    def __init__(self, code: str, detail: str = "", line: int | None = None) -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail, self.line = code, detail, line


class _Loader(yaml.SafeLoader):
    """Safe loader without aliases, so a small file cannot expand into a huge one."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.events.AliasEvent):
            raise yaml.YAMLError("aliases are not allowed")
        return super().compose_node(parent, index)


# Keep 2023-02 and 2023-02-01 as text instead of turning them into dates.
_Loader.yaml_implicit_resolvers = {
    key: [(tag, rx) for tag, rx in values if tag != "tag:yaml.org,2002:timestamp"]
    for key, values in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def parse_profile(source: str) -> Profile:
    if len(source) > MAX_PROFILE:
        raise ProfileError("profile_too_large")
    try:
        data = yaml.load(source, Loader=_Loader)  # noqa: S506 - subclass of SafeLoader
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        raise ProfileError(
            "profile_not_yaml",
            str(getattr(error, "problem", "") or ""),
            mark.line + 1 if mark else None,
        ) from error
    if not isinstance(data, dict):
        raise ProfileError("profile_not_yaml")
    try:
        return Profile.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise ProfileError("profile_invalid", f"{where}: {first['msg']}") from error


def _slug(text: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30] or "item"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    taken.add(name)
    return name


def _month(value: Any) -> str | None:
    match = re.match(r"(\d{4})(?:-(\d{2}))?", str(value or ""))
    return f"{match.group(1)}-{match.group(2) or '01'}" if match else None


def from_json_resume(raw: str) -> str:
    """JSON Resume (jsonresume.org) to profile YAML."""
    try:
        data = json.loads(raw)
        basics = data.get("basics") or {}
    except (ValueError, AttributeError) as error:
        raise ProfileError("resume_not_json") from error
    taken: set[str] = set()
    items: list[dict[str, Any]] = []

    def add(kind: str, rows: Any, title: str, org: str) -> None:
        for row in rows or []:
            heading = str(row.get(title) or row.get(org) or "").strip()
            if not heading:
                continue
            facts = [str(x).strip() for x in row.get("highlights") or [] if str(x).strip()]
            summary = str(row.get("summary") or row.get("description") or "").strip()
            item = {
                "id": _slug(str(row.get(org) or heading), taken),
                "kind": kind,
                "title": heading,
                "org": str(row.get(org) or "").strip() or None,
                "start": _month(row.get("startDate")),
                "end": _month(row.get("endDate")) or ("present" if row.get("startDate") else None),
                "facts": facts or ([summary] if summary else []),
            }
            if kind == "education" and row.get("studyType"):
                item["title"] = f"{row['studyType']} {heading}".strip()
            items.append({key: value for key, value in item.items() if value not in (None, [])})

    add("work", data.get("work"), "position", "name")
    add("project", data.get("projects"), "name", "entity")
    add("education", data.get("education"), "area", "institution")
    location = basics.get("location") or {}
    skills = [k for s in data.get("skills") or [] for k in [s.get("name"), *(s.get("keywords") or [])] if k]
    if skills:
        items.append({"id": _slug("skills", taken), "kind": "other", "title": "Skills", "skills": skills})
    profile = {
        "name": basics.get("name") or "",
        "email": basics.get("email") or "",
        "phone": basics.get("phone") or "",
        "location": ", ".join(x for x in (location.get("city"), location.get("countryCode")) if x),
        "links": [x for x in [basics.get("url")] if x],
        "languages": [
            {"name": row.get("language") or "", "level": row.get("fluency") or ""}
            for row in data.get("languages") or []
        ],
        "items": items,
    }
    source = yaml.safe_dump(profile, allow_unicode=True, sort_keys=False, width=100)
    parse_profile(source)
    return source
