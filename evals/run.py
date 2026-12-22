"""Measure the claim checker on the labelled sentences next to this file.

Usage: python evals/run.py [--misses] [--min-recall 0.9] [--max-false-alarms 0.1]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from claimcv.core.claims import check_claims
from claimcv.core.evidence import EvidenceIndex
from claimcv.core.jobs import parse_job
from claimcv.core.models import Profile, Verdict

HERE = Path(__file__).parent
FLAGGED = {Verdict.review, Verdict.blocked}


def evaluate(name: str) -> dict[str, object]:
    data = json.loads((HERE / f"{name}.json").read_text(encoding="utf-8"))
    profile = Profile.model_validate(yaml.safe_load((HERE / data["profile"]).read_text(encoding="utf-8")))
    index = EvidenceIndex(profile, data["today"])
    job = parse_job(data["job"]["text"], title=data["job"]["title"], org=data["job"]["org"])
    caught = blocked = alarms = wrong_blocks = supported = unsupported = 0
    misses: list[str] = []
    for case in data["cases"]:
        claims = check_claims(case["text"], index, job)
        verdicts = {claim.verdict for claim in claims}
        flagged = bool(verdicts & FLAGGED)
        if case["label"] == "unsupported":
            unsupported += 1
            caught += flagged
            blocked += Verdict.blocked in verdicts
            if not flagged:
                misses.append(f"missed ({case['kind']}): {case['text']}")
        else:
            supported += 1
            alarms += flagged
            wrong_blocks += Verdict.blocked in verdicts
            if flagged:
                codes = [r.code for claim in claims for r in claim.reasons]
                misses.append(f"false alarm {codes}: {case['text']}")
    return {
        "split": name,
        "unsupported": unsupported,
        "caught": caught,
        "blocked": blocked,
        "supported": supported,
        "false_alarms": alarms,
        "wrongly_blocked": wrong_blocks,
        "recall": round(caught / unsupported, 3),
        "precision": round(caught / (caught + alarms), 3) if caught + alarms else 0.0,
        "misses": misses,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--misses", action="store_true")
    parser.add_argument("--split", choices=["dev", "heldout"], action="append")
    parser.add_argument("--min-recall", type=float, default=0.0)
    parser.add_argument("--max-false-alarms", type=float, default=1.0)
    args = parser.parse_args()
    failed = False
    for split in args.split or ["dev", "heldout"]:
        result = evaluate(split)
        misses = result.pop("misses")
        print(json.dumps(result))
        if args.misses:
            print("\n".join(f"  {line}" for line in misses))  # type: ignore[union-attr]
        rate = result["false_alarms"] / result["supported"]  # type: ignore[operator]
        failed |= result["recall"] < args.min_recall or rate > args.max_false_alarms  # type: ignore[operator]
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
