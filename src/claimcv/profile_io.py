"""Read a profile from YAML, or convert a JSON Resume file."""

from __future__ import annotations

import json
import re
from typing import Any

import yaml
from pydantic import ValidationError

from .core.models import Profile, Text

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
        place = error.errors()[0]["loc"]
        node = _find(yaml.compose(source, Loader=_Loader), place)
        value = f": {node.value}" if isinstance(node, yaml.ScalarNode) else ""
        where = ".".join(str(part) for part in place)
        raise ProfileError("profile_invalid", f"{where}{value}"[:120], node.start_mark.line + 1) from error


def _child(node: yaml.Node, key: str) -> yaml.Node | None:
    if isinstance(node, yaml.MappingNode):
        return next((value for name, value in node.value if name.value == key), None)
    return None


def _find(node: Any, place: tuple[int | str, ...]) -> Any:
    """The node at `place`, or the closest one around it when the field is missing."""
    for part in place:
        if isinstance(node, yaml.SequenceNode) and isinstance(part, int):
            node = node.value[part]
        else:
            node = _child(node, str(part)) or node
    return node


def _last_line(node: yaml.Node) -> int:
    if isinstance(node, yaml.CollectionNode) and not node.flow_style and node.value:
        last = node.value[-1]
        return _last_line(last[1] if isinstance(last, tuple) else last)
    end = node.end_mark
    return int(end.line - 1 if end.column == 0 and end.line > node.start_mark.line else end.line)


def set_fact(source: str, item_id: str, position: int | None, fact: Text) -> str:
    """Replace fact number `position`, or add one, and leave the rest of the file, comments included, alone."""
    before = parse_profile(source)
    where = next((i for i, item in enumerate(before.items) if item.id == item_id), None)
    if where is None or not (position is None or 1 <= position <= len(before.items[where].facts)):
        raise ProfileError("fact_not_placed")
    item = _find(yaml.compose(source, Loader=_Loader), ("items", where))
    facts = _child(item, "facts")
    old = facts.value[position - 1] if position and isinstance(facts, yaml.SequenceNode) else None
    pairs = [f"{lang}: {json.dumps(text, ensure_ascii=False)}" for lang, text in fact if text]
    short = pairs[0][4:] if len(pairs) == 1 else f"{{{', '.join(pairs)}}}"
    if isinstance(old, yaml.ScalarNode) and old.style not in {"|", ">"}:
        after = source[: old.start_mark.index] + short + source[old.end_mark.index :]
    elif isinstance(facts, yaml.SequenceNode) and facts.flow_style:
        start = old.start_mark.index if old else facts.end_mark.index - 1
        end = old.end_mark.index if old else start
        after = f"{source[:start]}{', ' if facts.value and not old else ''}{short}{source[end:]}"
    else:
        lines = source.split("\n")
        known = isinstance(facts, yaml.SequenceNode)
        indent = " " * (facts.start_mark.column if known and facts else item.start_mark.column + 2)
        new = [f"{indent}{'  ' if row else '- '}{pair}" for row, pair in enumerate(pairs)]
        if len(pairs) == 1:
            new = [f"{indent}- {short}"]
        if not known:
            new.insert(0, f"{' ' * item.start_mark.column}facts:")
        end = _last_line(old or (facts if known and facts else item)) + 1
        lines[old.start_mark.line if old else end : end] = new
        after = "\n".join(lines)
    expected = before.model_copy(deep=True)
    rows = expected.items[where].facts
    if position:
        rows[position - 1] = fact
    else:
        rows.append(fact)
    try:
        exact = parse_profile(after) == expected
    except ProfileError:
        exact = False
    if not exact:
        raise ProfileError("fact_not_placed")
    return after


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
