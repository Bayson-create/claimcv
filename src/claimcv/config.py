"""Settings. Secrets come from the environment only and are never stored, echoed or logged."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


def default_home() -> Path:
    return Path(os.environ.get("CLAIMCV_HOME") or Path.home() / ".claimcv")


@dataclass(frozen=True)
class ModelSettings:
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)

    @property
    def is_local(self) -> bool:
        return (urlsplit(self.base_url).hostname or "") in {"localhost", "127.0.0.1", "::1"}


def model_from_env() -> ModelSettings | None:
    """A model is used only when both an address and a model name are set."""
    base = os.environ.get("CLAIMCV_LLM_BASE_URL", "").strip().rstrip("/")
    model = os.environ.get("CLAIMCV_LLM_MODEL", "").strip()
    if not base or not model:
        return None
    settings = ModelSettings(base, model, os.environ.get("CLAIMCV_LLM_API_KEY", "").strip())
    scheme = urlsplit(base).scheme
    if scheme != "https" and not (scheme == "http" and settings.is_local):
        raise ValueError("CLAIMCV_LLM_BASE_URL must use https, or http on localhost")
    return settings
