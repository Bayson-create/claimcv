from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from claimcv.core.claims import check_claims
from claimcv.core.evidence import EvidenceIndex
from claimcv.core.models import Claim, Job, Verdict


def one(text: str, index: EvidenceIndex, job: Job | None = None) -> Claim:
    claims = check_claims(text, index, job)
    assert len(claims) == 1, claims
    return claims[0]


def codes(claim: Claim) -> set[str]:
    return {reason.code for reason in claim.reasons}


def test_supported_claim_links_to_its_fact(index: EvidenceIndex) -> None:
    claim = one("I cut median alert latency from 9 minutes to 40 seconds.", index)
    assert claim.verdict is Verdict.verified
    assert claim.facts[0] == "tidewatch.1"


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("I reduced PostgreSQL storage cost by 58%.", "number_without_evidence"),
        ("I moved median alert latency from 40 seconds to 9 minutes.", "direction_reversed"),
        ("I increased PostgreSQL storage cost by 38%.", "direction_reversed"),
        ("I have run Terraform in production.", "skill_without_evidence"),
        ("I rebuilt the alert pipeline at Google.", "name_without_evidence"),
        ("I founded Tidewatch Systems.", "role_without_evidence"),
        ("I bring twelve years of backend experience.", "experience_too_long"),
        ("I am a world-class backend engineer.", "overclaim"),
        ("My work in 1999 covered PostgreSQL.", "number_without_evidence"),
        ("I joined Tidewatch Systems in 2023-03.", "number_without_evidence"),
        ("I used Kafka there. [[nowhere.1]]", "unknown_reference"),
        ("我精通 Python。", "overclaim"),
        ("我把告警延迟从 40 秒延长到了 9 分钟，从 40 秒到 9 分钟。", "direction_reversed"),
    ],
)
def test_unsupported_claims_are_blocked(text: str, code: str, index: EvidenceIndex) -> None:
    claim = one(text, index)
    assert claim.verdict is Verdict.blocked
    assert code in codes(claim)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("I cut PostgreSQL storage cost by more than 38%.", "bound_added"),
        ("I cut release time from 3 days to 40 seconds.", "mixed_sources"),
        ("I partitioned 140 PostgreSQL tables.", "number_counts_something_else"),
        ("I led the alert pipeline work on Kafka at Tidewatch Systems.", "role_from_elsewhere"),
        ("I am good with people.", "nothing_to_check"),
        ("I fixed every alert pipeline problem on Kafka.", "absolute_wording"),
        ("I scheduled maintenance for 140 wind turbines. [[tidewatch.1]]", "not_in_cited_fact"),
    ],
)
def test_doubtful_claims_need_a_person(text: str, code: str, index: EvidenceIndex) -> None:
    claim = one(text, index)
    assert claim.verdict is Verdict.review
    assert code in codes(claim)


@pytest.mark.parametrize(
    "text",
    [
        "Dear hiring team,",
        "I would be glad to talk.",
        "Mira Halvorsen",
        "## Experience",
        "Bergen · mira@example.com · +47 000 00 000",
        "I have not used Kubernetes yet.",
        "尊敬的招聘团队：",
    ],
)
def test_layout_courtesy_and_honest_gaps_are_not_claims(text: str, index: EvidenceIndex) -> None:
    assert one(text, index).verdict is Verdict.neutral


def test_skill_from_the_posting_is_not_evidence(index: EvidenceIndex, job: Job) -> None:
    assert one("Your team needs Kubernetes.", index, job).verdict is Verdict.neutral
    claim = one("Your team needs Kubernetes, and I have run it with Kubernetes operators.", index, job)
    assert claim.verdict is Verdict.blocked
    assert codes(claim) == {"skill_only_in_posting"}


def test_numbers_about_the_employer_come_from_the_posting(index: EvidenceIndex, job: Job) -> None:
    assert one("Your 300 substations need fast alerts.", index, job).verdict is Verdict.neutral
    assert codes(one("Your 900 substations need fast alerts.", index, job)) == {"not_in_posting"}


def test_units_are_normalised(index: EvidenceIndex) -> None:
    assert one("I cut median alert latency from 540 seconds to 40 s.", index).verdict is Verdict.verified


@given(st.text(max_size=400))
def test_any_text_gives_ordered_spans_inside_it(index: EvidenceIndex, text: str) -> None:
    claims = check_claims(text, index)
    position = 0
    for claim in claims:
        assert position <= claim.start < claim.end <= len(text)
        position = claim.end


@given(st.integers(min_value=2, max_value=9_999_999))
def test_no_invented_quantity_is_ever_verified(index: EvidenceIndex, value: int) -> None:
    known = {round(n.value) for fact in index.facts.values() for n in fact.numbers}
    if value in known or 1950 <= value <= 2099:
        return
    claim = one(f"I scheduled maintenance for {value} wind turbines.", index)
    assert claim.verdict is Verdict.blocked


def test_every_fact_verifies_itself(index: EvidenceIndex) -> None:
    for fact in index.facts.values():
        item = index.scopes[fact.item].item.facts[int(fact.ref.rsplit(".", 1)[1]) - 1]
        for text in (item.en, item.zh):
            verdicts = {claim.verdict for claim in check_claims(f"- {text}", index)}
            assert verdicts <= {Verdict.verified, Verdict.neutral}, (text, verdicts)
