"""Messages for the command line. The web app imports the same two files."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import Any

from .core.models import Lang


@cache
def catalogue(lang: Lang) -> dict[str, Any]:
    raw = (files("claimcv") / "locales" / f"{lang}.json").read_text(encoding="utf-8")
    data: dict[str, Any] = json.loads(raw)
    return data


def message(lang: Lang, section: str, code: str, **values: Any) -> str:
    template = str(catalogue(lang).get(section, {}).get(code, code))
    for key, value in values.items():
        template = template.replace(f"{{{key}}}", str(value))
    return " ".join(template.split())
