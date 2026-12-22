"""One entry point that combines the claim check with the writing notes."""

from __future__ import annotations

from .claims import check_claims
from .evidence import EvidenceIndex
from .letter import check_letter
from .models import CheckReport, Job, Verdict


def check_text(text: str, index: EvidenceIndex, job: Job | None = None, *, letter: bool = True) -> CheckReport:
    claims = check_claims(text, index, job)
    counts = {verdict: sum(c.verdict is verdict for c in claims) for verdict in Verdict}
    return CheckReport(
        claims=claims,
        notes=check_letter(text, job) if letter else [],
        verified=counts[Verdict.verified],
        review=counts[Verdict.review],
        blocked=counts[Verdict.blocked],
    )
