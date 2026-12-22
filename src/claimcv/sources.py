"""Public job boards. Only three fixed hosts can be contacted, so a pasted link cannot make
the server fetch anything else."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

import httpx

from .core.jobs import html_to_text, parse_job
from .core.models import Job

MAX_BYTES = 25_000_000
MAX_JOBS = 2_000
_BOARD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
_ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}",
}
_LINKS = (
    ("greenhouse", re.compile(r"^https://(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/([\w-]+)")),
    ("lever", re.compile(r"^https://jobs\.lever\.co/([\w-]+)")),
    ("ashby", re.compile(r"^https://jobs\.ashbyhq\.com/([\w-]+)")),
)


class SourceError(RuntimeError):
    """`code` maps to a message in both locales."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Board:
    provider: str
    board: str


def parse_board(value: str) -> Board:
    """Accepts 'greenhouse:acme' or the address of a careers page."""
    value = value.strip()
    for provider, pattern in _LINKS:
        if match := pattern.match(value):
            return Board(provider, match.group(1))
    provider, _, board = value.partition(":")
    if provider in _ENDPOINTS and _BOARD.match(board):
        return Board(provider, board)
    raise SourceError("board_not_recognised")


def fetch_board(source: Board, org: str, client: httpx.Client | None = None) -> list[Job]:
    if source.provider not in _ENDPOINTS or not _BOARD.match(source.board):
        raise SourceError("board_not_recognised")
    owned = client is None
    client = client or httpx.Client(timeout=30, follow_redirects=False, headers={"User-Agent": "claimcv"})
    try:
        with client.stream("GET", _ENDPOINTS[source.provider].format(board=source.board)) as response:
            if response.status_code == 404:
                raise SourceError("board_not_found")
            if response.status_code != 200:
                raise SourceError("board_unavailable")
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise SourceError("board_too_large")
        payload = httpx.Response(200, content=bytes(body)).json()
    except (httpx.HTTPError, ValueError) as error:
        raise SourceError("board_unavailable") from error
    finally:
        if owned:
            client.close()
    return _READERS[source.provider](payload, org)


def _greenhouse(payload: Any, org: str) -> list[Job]:
    rows = payload.get("jobs", []) if isinstance(payload, dict) else []
    return [
        parse_job(
            html_to_text(html.unescape(str(row.get("content") or ""))),
            title=str(row.get("title") or "")[:300],
            org=org or str(row.get("company_name") or ""),
            location=str((row.get("location") or {}).get("name") or ""),
            url=_web(row.get("absolute_url")),
        )
        for row in rows[:MAX_JOBS]
    ]


def _lever(payload: Any, org: str) -> list[Job]:
    jobs = []
    for row in payload[:MAX_JOBS] if isinstance(payload, list) else []:
        parts = [str(row.get("descriptionPlain") or "")]
        for block in row.get("lists") or []:
            parts.append(f"{block.get('text', '')}\n{html_to_text(str(block.get('content') or ''))}")
        parts.append(str(row.get("additionalPlain") or ""))
        jobs.append(
            parse_job(
                "\n\n".join(parts),
                title=str(row.get("text") or "")[:300],
                org=org,
                location=str((row.get("categories") or {}).get("location") or ""),
                url=_web(row.get("hostedUrl")),
            )
        )
    return jobs


def _ashby(payload: Any, org: str) -> list[Job]:
    rows = payload.get("jobs", []) if isinstance(payload, dict) else []
    return [
        parse_job(
            html_to_text(str(row.get("descriptionHtml") or "")),
            title=str(row.get("title") or "")[:300],
            org=org,
            location=str(row.get("location") or ""),
            url=_web(row.get("jobUrl")),
        )
        for row in rows[:MAX_JOBS]
        if row.get("isListed", True)
    ]


def _web(value: Any) -> str:
    text = str(value or "")
    return text if text.startswith("https://") else ""


_READERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby}
