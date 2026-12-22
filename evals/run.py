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
# "blind" is the honest number: nobody may tune the rules on it.
SPLITS = ["dev", "heldout", "nurse", "analyst", "blind"]
FLAGGED = {Verdict.review, Verdict.blocked}


def evaluate(name: str) -> dict[str, object]:
    data = json.loads((HERE / f"{name}.json").read_text(encoding="utf-8"))
    source = data["profile"]
    if source.endswith(".yaml"):
        source = (HERE / source).read_text(encoding="utf-8")
    index = EvidenceIndex(Profile.model_validate(yaml.safe_load(source)), data["today"])
    posting = data.get("job")
    job = parse_job(posting["text"], title=posting["title"], org=posting["org"]) if posting else None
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
    parser.add_argument("--split", choices=SPLITS, action="append")
    parser.add_argument("--min-recall", type=float, default=0.0)
    parser.add_argument("--max-false-alarms", type=float, default=1.0)
    args = parser.parse_args()
    failed = False
    for split in args.split or SPLITS:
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
