"""Use cases. The API and the command line both go through this class."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from importlib.resources import files
from typing import Any, Literal

import yaml

from .core.check import check_text
from .core.compose import compose_cv, compose_letter, pick_language
from .core.evidence import EvidenceIndex, strip_refs
from .core.jobs import dedup_key, parse_job
from .core.match import match_job
from .core.models import CheckReport, Decision, Item, Job, Lang, MatchReport, Profile, Text
from .export import Format, render
from .llm import Writer
from .profile_io import add_item, drop_fact, drop_item, edit_item, parse_profile, set_fact
from .sources import Board, fetch_board, parse_board
from .store import Store

Kind = Literal["letter", "cv"]
MAX_TEXT = 60_000


class ServiceError(RuntimeError):
    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def current_month() -> str:
    return date.today().strftime("%Y-%m")


class Service:
    def __init__(
        self, store: Store, writer: Writer | None = None, today: Callable[[], str] = current_month
    ) -> None:
        self.store, self.writer, self._today = store, writer, today

    # -- evidence

    def index(self) -> EvidenceIndex:
        _, source = self.store.profile_source()
        profile = parse_profile(source) if source else Profile(name="")
        return EvidenceIndex(profile, self._today())

    def profile(self) -> dict[str, Any]:
        version, source = self.store.profile_source()
        index = self.index()
        return {
            "version": version,
            "source": source,
            "profile": index.profile,
            "years": index.years(),
            "facts": len(index.facts),
            "disagree": [fact.ref for fact in index.facts.values() if fact.disagrees],
        }

    def save_profile(self, source: str, base_version: int) -> dict[str, Any]:
        parse_profile(source)
        self.store.save_profile(source, base_version)
        return self.profile()

    def _evidence(self) -> str:
        _, source = self.store.profile_source()
        if not source:
            raise ServiceError("no_evidence")
        return str(source)

    def set_fact(self, item: str, position: int | None, en: str, zh: str, base_version: int) -> dict[str, Any]:
        en, zh = (" ".join(text.split()) for text in (en, zh))
        if not en and not zh:
            raise ServiceError("fact_empty")
        return self.save_profile(set_fact(self._evidence(), item, position, Text(en=en, zh=zh)), base_version)

    def drop_fact(self, item: str, position: int, base_version: int) -> dict[str, Any]:
        return self.save_profile(drop_fact(self._evidence(), item, position), base_version)

    def put_item(self, item: Item, name: str, base_version: int) -> dict[str, Any]:
        """Change the item with this id, or add one when the id is new."""
        if item.start and item.end and item.end != "present" and item.end < item.start:
            raise ServiceError("dates_reversed")
        _, source = self.store.profile_source()
        known = {i.id for i in parse_profile(source).items} if source else set()
        after = edit_item(source, item) if item.id in known else add_item(source or "", item, name)
        return self.save_profile(after, base_version)

    def drop_item(self, item: str, base_version: int) -> dict[str, Any]:
        return self.save_profile(drop_item(self._evidence(), item), base_version)

    # -- jobs

    def add_job(self, text: str, title: str, org: str, location: str, url: str) -> int:
        if not text.strip():
            raise ServiceError("posting_empty")
        if len(text) > MAX_TEXT:
            raise ServiceError("text_too_long", 413)
        if url and not url.startswith(("https://", "http://")):
            raise ServiceError("link_invalid")
        job = parse_job(text, title=title, org=org, location=location, url=url)
        job_id, _ = self.store.add_job(job, dedup_key(url=url, org=org, title=job.title))
        return job_id

    def headline(self, text: str) -> dict[str, str]:
        """What a posting says about itself, to be corrected before it is saved."""
        job = parse_job(text[:MAX_TEXT])
        return {"title": job.title, "org": job.org, "location": job.location}

    def edit_job(self, job_id: int, title: str, org: str, location: str) -> None:
        if not title.strip():
            raise ServiceError("request_invalid", 422)
        job: Job = self.store.job(job_id)["job"]
        self.store.update_job(job_id, job.model_copy(update={"title": title, "org": org, "location": location}))

    def jobs(self) -> list[dict[str, Any]]:
        index = self.index()
        rows = []
        for row in self.store.jobs():
            job: Job = row["job"]
            report = match_job(job, index)
            rows.append(
                {
                    "id": row["id"],
                    "title": job.title,
                    "org": job.org,
                    "location": job.location,
                    "status": row["status"],
                    "origin": row["origin"],
                    "decision": report.decision,
                    "score": report.score,
                    "must_covered": report.must_covered,
                    "must_total": report.must_total,
                    **self._open_claims(row["id"], job, index),
                }
            )
        order = {Decision.pursue: 0, Decision.consider: 1, Decision.skip: 2}
        return sorted(rows, key=lambda r: (order[r["decision"]], -r["score"], -r["id"]))

    def _open_claims(self, job_id: int, job: Job, index: EvidenceIndex) -> dict[str, Any]:
        """Changed evidence can unsettle a letter written long ago, so the list says which."""
        reports = [
            check_text(draft["text"], index, job, letter=kind == "letter")
            for kind in ("letter", "cv")
            if (draft := self.store.draft(job_id, kind))
        ]
        return {
            "blocked": sum(r.blocked for r in reports),
            "review": sum(r.review for r in reports),
            "facts": sorted({fact for r in reports for claim in r.claims for fact in claim.facts}),
        }

    def job(self, job_id: int) -> dict[str, Any]:
        row = self.store.job(job_id)
        index = self.index()
        job: Job = row["job"]
        drafts = {}
        for kind in ("letter", "cv"):
            draft = self.store.draft(job_id, kind)
            if draft:
                draft["report"] = check_text(draft["text"], index, job, letter=kind == "letter")
            drafts[kind] = draft
        return {
            "id": job_id,
            "job": job,
            "status": row["status"],
            "match": match_job(job, index),
            "language": pick_language(job),
            "drafts": drafts,
        }

    def check(self, text: str, job_id: int | None, kind: Kind) -> CheckReport:
        if len(text) > MAX_TEXT:
            raise ServiceError("text_too_long", 413)
        job = self.store.job(job_id)["job"] if job_id is not None else None
        return check_text(text, self.index(), job, letter=kind == "letter")

    # -- drafts

    def write(self, job_id: int, kind: Kind, lang: Lang, base_version: int, use_model: bool) -> None:
        index = self.index()
        if not index.facts:
            raise ServiceError("no_evidence", 409)
        job: Job = self.store.job(job_id)["job"]
        report: MatchReport = match_job(job, index)
        author = "composer"
        if kind == "cv":
            text = compose_cv(job, report, index, lang)
        elif use_model:
            if self.writer is None:
                raise ServiceError("model_not_configured", 409)
            text, author = self.writer.letter(job, report, index, lang).text, "model"
        else:
            text = compose_letter(job, report, index, lang)
        self.store.save_draft(job_id, kind, strip_refs(text), author, base_version)

    def save_draft(self, job_id: int, kind: Kind, text: str, base_version: int) -> None:
        if len(text) > MAX_TEXT:
            raise ServiceError("text_too_long", 413)
        self.store.save_draft(job_id, kind, text, "you", base_version)

    def export(self, job_id: int, kind: Kind, fmt: Format, acknowledge: bool) -> bytes:
        """A draft with blocked claims only leaves the tool after an explicit, recorded override."""
        draft = self.store.draft(job_id, kind)
        if not draft:
            raise ServiceError("no_draft", 404)
        job: Job = self.store.job(job_id)["job"]
        report = check_text(draft["text"], self.index(), job, letter=False)
        if report.blocked and not acknowledge:
            raise ServiceError("blocked_claims", 409)
        if report.blocked:
            self.store.record(
                job_id,
                "export_override",
                {"kind": kind, "version": draft["version"], "blocked": report.blocked},
            )
        return render(draft["text"], fmt, pick_language(job))

    def file_name(self, job_id: int, kind: Kind, fmt: Format) -> str:
        job: Job = self.store.job(job_id)["job"]
        parts = [re.sub(r"[^\w.-]+", "-", part).strip("-.")[:40] for part in (job.org, job.title)]
        return "-".join(part for part in [*parts, kind] if part) + f".{fmt}"

    # -- job boards

    def add_source(self, value: str, org: str) -> int:
        board = parse_board(value)
        return self.store.add_source(board.provider, board.board, org or board.board)

    def scan(self, source_id: int | None = None) -> dict[str, int]:
        """Store postings that pass the gate. Weak matches are counted, not stored."""
        index = self.index()
        if not index.facts:
            raise ServiceError("no_evidence", 409)
        seen = added = 0
        for source in self.store.sources():
            if source_id is not None and source["id"] != source_id:
                continue
            for job in fetch_board(Board(source["provider"], source["board"]), source["org"]):
                seen += 1
                if not job.requirements or match_job(job, index).decision is Decision.skip:
                    continue
                _, created = self.store.add_job(
                    job, dedup_key(url=job.url, org=job.org, title=job.title), "scan"
                )
                added += created
            self.store.mark_scanned(source["id"])
        return {"seen": seen, "added": added}

    # -- demo

    def load_demo(self) -> None:
        """Fictional data, only into an empty database."""
        version, _ = self.store.profile_source()
        if version or self.store.jobs():
            return
        demo = files("claimcv") / "demo"
        self.store.save_profile((demo / "profile.yaml").read_text(encoding="utf-8"), 0)
        rows = yaml.safe_load((demo / "jobs.yaml").read_text(encoding="utf-8"))
        ids = [self.add_job(r["text"], r["title"], r["org"], r.get("location", ""), "") for r in reversed(rows)]
        first = ids[-1]
        self.store.save_draft(first, "letter", (demo / "letter.md").read_text(encoding="utf-8"), "you", 0)
        self.store.set_status(first, "preparing")
