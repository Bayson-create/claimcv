"""Read a profile from YAML, or convert a JSON Resume file."""

from __future__ import annotations

import json
import re
from typing import Any

import yaml
from pydantic import ValidationError

from .core.models import Item, Profile, Text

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


def _child(node: yaml.Node | None, key: str) -> yaml.Node | None:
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


def _inline(value: Text | str | list[str]) -> str:
    """A value on one line. JSON strings are valid YAML, whatever characters they hold."""
    if not isinstance(value, Text):
        return json.dumps(value, ensure_ascii=False)
    pairs = [(lang, text) for lang, text in value if text]
    if len(pairs) == 1 and Text.model_validate(pairs[0][1]) == value:
        return json.dumps(pairs[0][1], ensure_ascii=False)
    return "{" + ", ".join(f"{lang}: {json.dumps(text, ensure_ascii=False)}" for lang, text in pairs) + "}"


def _locate(source: str, item_id: str) -> tuple[Profile, int, Any]:
    profile = parse_profile(source)
    where = next((i for i, item in enumerate(profile.items) if item.id == item_id), None)
    if where is None:
        raise ProfileError("fact_not_placed")
    return profile, where, _find(yaml.compose(source, Loader=_Loader), ("items", where))


def _confirmed(after: str, expected: Profile) -> str:
    """An edit counts only when the file now says exactly what was asked, and nothing else changed."""
    try:
        exact = parse_profile(after) == expected
    except ProfileError:
        exact = False
    if not exact:
        raise ProfileError("fact_not_placed")
    return after


def set_fact(source: str, item_id: str, position: int | None, fact: Text) -> str:
    """Replace fact number `position`, or add one, and leave the rest of the file, comments included, alone."""
    before, where, item = _locate(source, item_id)
    if not (position is None or 1 <= position <= len(before.items[where].facts)):
        raise ProfileError("fact_not_placed")
    facts = _child(item, "facts")
    known = isinstance(facts, yaml.SequenceNode)
    old = facts.value[position - 1] if position and isinstance(facts, yaml.SequenceNode) else None
    short = _inline(fact)
    if isinstance(old, yaml.ScalarNode) and old.style not in {"|", ">"}:
        after = source[: old.start_mark.index] + short + source[old.end_mark.index :]
    elif isinstance(facts, yaml.SequenceNode) and facts.flow_style:
        start = old.start_mark.index if old else facts.end_mark.index - 1
        end = old.end_mark.index if old else start
        after = f"{source[:start]}{', ' if facts.value and not old else ''}{short}{source[end:]}"
    else:
        lines = source.split("\n")
        indent = " " * (facts.start_mark.column if known and facts else item.start_mark.column + 2)
        pairs = [f"{lang}: {json.dumps(text, ensure_ascii=False)}" for lang, text in fact if text]
        new = [f"{indent}{'  ' if row else '- '}{pair}" for row, pair in enumerate(pairs)]
        if not short.startswith("{"):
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
    return _confirmed(after, expected)


def drop_fact(source: str, item_id: str, position: int) -> str:
    before, where, item = _locate(source, item_id)
    facts = _child(item, "facts")
    if not isinstance(facts, yaml.SequenceNode) or not 1 <= position <= len(facts.value):
        raise ProfileError("fact_not_placed")
    expected = before.model_copy(deep=True)
    del expected.items[where].facts[position - 1]
    if len(facts.value) == 1:
        return _confirmed(_set_key(source, item, "facts", None), expected)
    old = facts.value[position - 1]
    if facts.flow_style:
        first = position == 1
        start = old.start_mark.index if first else facts.value[position - 2].end_mark.index
        end = facts.value[1].start_mark.index if first else old.end_mark.index
        return _confirmed(source[:start] + source[end:], expected)
    lines = source.split("\n")
    del lines[old.start_mark.line : _last_line(old) + 1]
    return _confirmed("\n".join(lines), expected)


def _set_key(source: str, item: Any, key: str, value: str | None) -> str:
    """Write, replace or remove one field of a block-style item."""
    if item.flow_style:
        raise ProfileError("fact_not_placed")
    lines = source.split("\n")
    name, old = next(((k, v) for k, v in item.value if k.value == key), (None, None))
    if name is None or old is None:
        if value is not None:
            title = next(v for k, v in item.value if k.value == "title")
            lines.insert(_last_line(title) + 1, f"{' ' * item.start_mark.column}{key}: {value}")
        return "\n".join(lines)
    scalar = isinstance(old, yaml.ScalarNode) and old.style not in {"|", ">"} and old.value
    if value is not None and (scalar or getattr(old, "flow_style", False)):
        return source[: old.start_mark.index] + value + source[old.end_mark.index :]
    first = name.start_mark.line
    lead = lines[first][: name.start_mark.column]
    if value is None and lead.strip():
        raise ProfileError("fact_not_placed")  # the dash of the list is on this line
    lines[first : _last_line(old) + 1] = [] if value is None else [f"{lead}{key}: {value}"]
    return "\n".join(lines)


def edit_item(source: str, item: Item) -> str:
    """Bring title, employer, dates and skills of an existing item in line with `item`. Facts stay."""
    before, where, _ = _locate(source, item.id)
    fields = {"title": item.title, "org": item.org, "start": item.start, "end": item.end, "skills": item.skills}
    expected = before.model_copy(deep=True)
    after = source
    for key, value in fields.items():
        if getattr(before.items[where], key) == value:
            continue
        node = _find(yaml.compose(after, Loader=_Loader), ("items", where))
        shown = str(value or "") if key in {"start", "end"} else _inline(value) if value else None
        after = _set_key(after, node, key, shown or None)
        setattr(expected.items[where], key, value)
    return _confirmed(after, expected)


def add_item(source: str, item: Item, name: str = "") -> str:
    """Append an item, or start a new file with it."""
    if not source.strip():
        source = f"name: {json.dumps(name, ensure_ascii=False)}\n"
    before = parse_profile(source)
    root = yaml.compose(source, Loader=_Loader)
    items = _child(root, "items")
    named = Text.model_validate(item.org or item.title)
    expected = before.model_copy(deep=True)
    expected.items.append(item := item.model_copy(update={"id": _slug(named.en, {i.id for i in before.items})}))
    block = isinstance(items, yaml.SequenceNode) and not items.flow_style
    indent = " " * (items.start_mark.column if block and items else 2)
    new = [f"- id: {item.id}", f"  kind: {item.kind}", f"  title: {_inline(item.title)}"]
    if item.org:
        new.append(f"  org: {_inline(item.org)}")
    new += [f"  {key}: {value}" for key, value in (("start", item.start), ("end", item.end)) if value]
    if item.skills:
        new.append(f"  skills: {_inline(item.skills)}")
    if item.facts:
        new += ["  facts:", *(f"    - {_inline(fact)}" for fact in item.facts)]
    new = [indent + line for line in new]
    lines = source.rstrip("\n").split("\n")
    if block and items:
        end = _last_line(items) + 1
        lines[end:end] = new
    elif items is None:
        lines += ["items:", *new]
    elif isinstance(items, yaml.SequenceNode) and not items.value:
        lines[items.start_mark.line : items.end_mark.line + 1] = ["items:", *new]
    return _confirmed("\n".join(lines) + "\n", expected)


def drop_item(source: str, item_id: str) -> str:
    before, where, item = _locate(source, item_id)
    items = _child(yaml.compose(source, Loader=_Loader), "items")
    if item.flow_style or not isinstance(items, yaml.SequenceNode):
        raise ProfileError("fact_not_placed")
    lines = source.split("\n")
    del lines[item.start_mark.line : _last_line(item) + 1]
    if len(before.items) == 1:
        lines[items.start_mark.line - 1] = "items: []"
    expected = before.model_copy(deep=True)
    del expected.items[where]
    return _confirmed("\n".join(lines), expected)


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
