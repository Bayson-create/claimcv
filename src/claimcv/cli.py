"""Command line: `claimcv serve`, `check`, `match`, `scan`, `import-resume`."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .config import default_home, model_from_env
from .core.check import check_text
from .core.evidence import EvidenceIndex
from .core.jobs import parse_job
from .core.match import match_job
from .core.models import Job, Lang, Verdict
from .i18n import message
from .llm import Writer
from .profile_io import ProfileError, from_json_resume, parse_profile
from .service import Service, ServiceError, current_month
from .sources import SourceError
from .store import Store

_MARK = {
    Verdict.verified: "ok ",
    Verdict.review: "?  ",
    Verdict.blocked: "x  ",
    Verdict.neutral: "   ",
}


def _language(value: str | None) -> Lang:
    if value in {"en", "zh"}:
        return "zh" if value == "zh" else "en"
    return "zh" if os.environ.get("LANG", "").lower().startswith("zh") else "en"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claimcv", description="Job applications where every claim has a receipt."
    )
    parser.add_argument("--version", action="version", version=f"claimcv {__version__}")
    parser.add_argument("--lang", choices=["en", "zh"], help="language of messages")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="open the web app")
    serve.add_argument("--port", type=int, default=8755)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument(
        "--allow-network", action="store_true", help="permit a non-local --host (there is no login)"
    )
    serve.add_argument("--demo", action="store_true", help="use fictional data in a separate database")
    serve.add_argument("--no-browser", action="store_true")

    check = commands.add_parser("check", help="check a letter or CV against your evidence")
    check.add_argument("draft", type=Path)
    check.add_argument("--evidence", type=Path, required=True)
    check.add_argument("--job", type=Path)
    check.add_argument("--org", default="")
    check.add_argument("--format", choices=["text", "json"], default="text")
    check.add_argument("--strict", action="store_true", help="also fail on claims to review")

    match = commands.add_parser("match", help="compare a posting with your evidence")
    match.add_argument("job", type=Path)
    match.add_argument("--evidence", type=Path, required=True)
    match.add_argument("--format", choices=["text", "json"], default="text")

    commands.add_parser("scan", help="read all saved job boards once")

    resume = commands.add_parser("import-resume", help="turn a JSON Resume file into an evidence file")
    resume.add_argument("resume", type=Path)
    resume.add_argument("output", type=Path)
    return parser


def _evidence(path: Path) -> EvidenceIndex:
    return EvidenceIndex(parse_profile(path.read_text(encoding="utf-8")), current_month())


def _job(path: Path | None, org: str = "") -> Job | None:
    return parse_job(path.read_text(encoding="utf-8"), org=org) if path else None


def _check(args: argparse.Namespace, lang: Lang) -> int:
    report = check_text(
        args.draft.read_text(encoding="utf-8"), _evidence(args.evidence), _job(args.job, args.org)
    )
    if args.format == "json":
        print(report.model_dump_json(indent=2))
    else:
        for claim in report.claims:
            if claim.verdict is Verdict.neutral:
                continue
            source = f"  [{', '.join(claim.facts)}]" if claim.facts else ""
            print(f"{_MARK[claim.verdict]}{claim.text}{source}")
            for reason in claim.reasons:
                print(f"     - {message(lang, 'reasons', reason.code, value=reason.value)}")
        for note in report.notes:
            print(f"i  {message(lang, 'notes', note.code, value=note.value, limit=note.limit)}")
        print(
            message(
                lang,
                "cli",
                "summary",
                blocked=report.blocked,
                review=report.review,
                verified=report.verified,
            )
        )
    return int(bool(report.blocked or (args.strict and report.review)))


def _match(args: argparse.Namespace, lang: Lang) -> int:
    job = _job(args.job)
    assert job is not None  # noqa: S101 - argparse requires the path
    report = match_job(job, _evidence(args.evidence))
    if args.format == "json":
        print(report.model_dump_json(indent=2))
        return 0
    print(f"{message(lang, 'decision', report.decision.value)} ({report.score:.0%})")
    for row in report.matches:
        missing = f" ({', '.join(row.missing)})" if row.missing else ""
        print(f"- {message(lang, 'coverage', row.status.value)}: {row.requirement.text}{missing}")
    return 0


def _serve(args: argparse.Namespace, lang: Lang) -> int:
    import uvicorn

    from .api import create_app

    if args.host not in {"127.0.0.1", "localhost", "::1"} and not args.allow_network:
        print(
            "ClaimCV has no login. Add --allow-network to listen on other addresses.",
            file=sys.stderr,
        )
        return 2
    settings = model_from_env()
    store = Store(default_home() / ("demo.db" if args.demo else "claimcv.db"))
    service = Service(store, Writer(settings) if settings else None)
    if args.demo:
        service.load_demo()
    url = f"http://localhost:{args.port}/"
    print(message(lang, "cli", "running", url=url), flush=True)
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run(create_app(service), host=args.host, port=args.port, log_level="warning")
    return 0


def _scan(lang: Lang) -> int:
    result = Service(Store(default_home() / "claimcv.db")).scan()
    print(message(lang, "cli", "scan_result", **result))
    return 0


def _import(args: argparse.Namespace, lang: Lang) -> int:
    if args.output.exists():
        print(f"{args.output} already exists", file=sys.stderr)
        return 2
    args.output.write_text(from_json_resume(args.resume.read_text(encoding="utf-8")), encoding="utf-8")
    print(message(lang, "cli", "wrote", path=args.output))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    lang = _language(args.lang)
    try:
        if args.command == "check":
            return _check(args, lang)
        if args.command == "match":
            return _match(args, lang)
        if args.command == "serve":
            return _serve(args, lang)
        if args.command == "scan":
            return _scan(lang)
        return _import(args, lang)
    except ProfileError as error:
        print(f"{message(lang, 'errors', error.code)} {error.detail}".strip(), file=sys.stderr)
    except (ServiceError, SourceError) as error:
        print(message(lang, "errors", error.code), file=sys.stderr)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
