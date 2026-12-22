from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from claimcv.core.claims import check_claims
from claimcv.core.evidence import EvidenceIndex
from claimcv.core.models import Claim, Job, Verdict
from claimcv.profile_io import parse_profile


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


NURSE = """
name: T
items:
  - id: ward
    kind: work
    title: { en: Charge Nurse, zh: 护士长 }
    org: { en: Olwen Hospital, zh: 圣奥尔温医院 }
    start: 2021-01
    end: present
    skills: [Triage]
    facts:
      - en: Cut infections in the intensive care unit from 12 to 3 per year.
        zh: 把重症监护室的感染从每年 12 例降到 3 例。
      - en: Led 4 nurses and 1 doctor.
        zh: 带领 4 名护士和 1 名医生。
      - en: Raised booking completion from 54% to 67%.
        zh: 把预约完成率从 54% 提升到 67%。
  - id: clinic
    kind: work
    title: { en: Staff Nurse, zh: 注册护士 }
    org: { en: Marlow Clinic, zh: 马洛诊所 }
    start: 2018-01
    end: 2020-12
    facts:
      - en: Trained 24 nurses with Google Sheets.
        zh: 用 Google 表格培训 24 名护士。
"""


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("I trained two dozen nurses at Marlow Clinic.", False),
        ("我培训过二十四名护士。", False),
        ("I cut infections in the ICU by 75%.", False),
        ("I led a five-person team at Olwen Hospital.", False),
        ("I raised booking completion by 13 percentage points.", False),
        ("I have worked at Olwen Hospital for more than five years.", False),
        ("I am experienced in triage.", False),
        ("I have worked at Olwen Hospital for eight years.", True),
        ("我把感染率降低了95%。", True),
        ("我培训了120名护士。", True),
        ("我在北京协和医院工作。", True),
        ("At Marlow Clinic I cut infections from 12 to 3 per year.", True),
        ("我把预约完成率从67%提升到了54%。", True),
        ("I worked at Google.", True),
        ("I published my work in a peer-reviewed journal.", True),
        ("我拥有十五年的护理经验。", True),
    ],
)
def test_sentences_that_independent_authors_wrote(text: str, flagged: bool) -> None:
    index = EvidenceIndex(parse_profile(NURSE), "2026-12")
    claims = check_claims(text, index)
    assert any(c.verdict in (Verdict.blocked, Verdict.review) for c in claims) is flagged, claims
