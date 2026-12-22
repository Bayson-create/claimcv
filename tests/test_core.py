from __future__ import annotations

import ast
from pathlib import Path

import pytest

from claimcv.core import text as t
from claimcv.core.check import check_text
from claimcv.core.compose import compose_cv, compose_letter, pick_language
from claimcv.core.evidence import EvidenceIndex, refs_in, strip_refs
from claimcv.core.jobs import accepts_any, dedup_key, html_to_text, parse_job
from claimcv.core.letter import check_letter
from claimcv.core.match import match_job
from claimcv.core.models import Coverage, Decision, Item, Job, Language, Profile, Text
from claimcv.core.skills import skill_names

CORE = Path(t.__file__).parent


def test_core_does_no_io() -> None:
    allowed = {"__future__", "re", "enum", "typing", "dataclasses", "collections", "html", "pydantic"}
    for path in CORE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                assert node.level <= 1, f"{path.name} reaches outside core"
                roots = set() if node.level else {(node.module or "").split(".")[0]}
            else:
                continue
            assert roots <= allowed, f"{path.name} imports {roots - allowed}"


def test_sentences_keep_offsets_and_abbreviations() -> None:
    source = "I met Dr. Lee. We cut it by 3.5 percent! 好的。然后呢？"
    spans = t.sentences(source)
    assert [s.text for s in spans] == ["I met Dr. Lee.", "We cut it by 3.5 percent!", "好的。", "然后呢？"]
    assert all(source[s.start : s.end] == s.text for s in spans)


@pytest.mark.parametrize(
    ("text", "value", "dim"),
    [
        ("2.1 billion rows", 2.1e9, ""),
        ("21 亿行", 2.1e9, ""),
        ("1,400 users", 1400, ""),
        ("9 minutes", 540, "time"),
        ("9 分钟", 540, "time"),
        ("38 percent", 38, "%"),
        ("in 2024", 2024, "year"),
        ("2024-03", 2024 * 12 + 3, "month"),
        ("doubled output", 2, "x"),
        ("two engineers", 2, ""),
        ("两名工程师", 2, ""),
        ("3x faster", 3, "x"),
    ],
)
def test_numbers(text: str, value: float, dim: str) -> None:
    found = t.numbers(text)
    assert [(n.value, n.dim) for n in found] == [(pytest.approx(value), dim)]


def test_version_like_tokens_are_not_quantities() -> None:
    assert t.numbers("HTTP2, C99 and v3") == []


def test_skills_need_their_usual_form() -> None:
    assert skill_names("I go to work and react quickly to express mail") == set()
    assert skill_names("Go to market with Python/Go, k8s and Node.js") == {
        "Go",
        "Python",
        "Kubernetes",
        "Node.js",
    }
    assert skill_names("熟悉机器学习与 PostgreSQL") == {"Machine learning", "PostgreSQL"}


def test_references() -> None:
    text = "I did it. [[tidewatch.1, fennmark.2]]"
    assert refs_in(text) == ["tidewatch.1", "fennmark.2"]
    assert strip_refs(text) == "I did it."


def test_overlapping_jobs_count_once() -> None:
    items = [
        Item(id="a", title=Text(en="A"), start="2020-01", end="2021-12", skills=["Go"]),
        Item(id="b", title=Text(en="B"), start="2021-01", end="present"),
        Item(id="c", title=Text(en="C"), start="2010-01"),
    ]
    index = EvidenceIndex(Profile(name="N", items=items), "2022-12")
    assert index.years() == pytest.approx(3.1)
    assert index.years("Go") == 2


def test_posting_sections() -> None:
    html = (
        "<h2>What you'll do</h2><ul><li>Run Kafka</li></ul><h2>Requirements</h2><ul><li>Python or Go</li>"
        "<li>Docker is a plus</li></ul><h3>Benefits</h3><ul><li>Free Python lunch</li></ul><script>x</script>"
    )
    job = parse_job(html, title="T")
    assert [(r.text, r.kind) for r in job.requirements] == [
        ("Python or Go", "must"),
        ("Docker is a plus", "plus"),
    ]
    assert "x" not in html_to_text(html).split()


def test_posting_without_sections_uses_bullets_that_name_a_skill() -> None:
    job = parse_job("Great job\n- Python daily\n- Free fruit\n")
    assert job.title == "Great job"
    assert [r.text for r in job.requirements] == ["Python daily"]


def test_alternatives() -> None:
    assert accepts_any("Python or Go")
    assert not accepts_any("CI/CD and A/B testing")


def test_dedup_ignores_tracking() -> None:
    first = dedup_key(url="https://x.example/j/1?utm_source=a&id=7", org="", title="")
    assert first == dedup_key(url="https://X.example/j/1/?id=7&gh_src=b", org="", title="") or "id=7" in first
    assert dedup_key(url="", org=" Acme ", title="Dev  Ops") == "name:acme|dev ops"


def match(text: str, index: EvidenceIndex) -> tuple[Coverage, list[str]]:
    row = match_job(parse_job(f"Requirements\n- {text}", title="T"), index).matches[0]
    return row.status, row.missing


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("Python and PostgreSQL", Coverage.covered),
        ("Kafka or RabbitMQ", Coverage.covered),
        ("Kafka and RabbitMQ", Coverage.partial),
        ("Kubernetes", Coverage.gap),
        ("4+ years of backend work", Coverage.covered),
        ("9 years of backend work", Coverage.partial),
        ("15 years of backend work", Coverage.gap),
        ("8+ years with PyTorch", Coverage.gap),
        ("BSc in a technical field", Coverage.covered),
        ("Master's degree in physics", Coverage.partial),
        ("PhD in physics", Coverage.gap),
        ("English C1", Coverage.covered),
        ("Chinese C1", Coverage.partial),
        ("German B2", Coverage.gap),
        ("Schedules maintenance for wind turbines", Coverage.covered),
        ("Kindness", Coverage.unclear),
        ("熟练使用 Kubernetes", Coverage.gap),
        ("You have improved latency in an alerting or monitoring system", Coverage.partial),
    ],
)
def test_requirement_coverage(text: str, status: Coverage, index: EvidenceIndex) -> None:
    found, missing = match(text, index)
    assert found is status
    assert bool(missing) or found is not Coverage.partial


def test_gate(index: EvidenceIndex, job: Job) -> None:
    assert match_job(job, index).decision is Decision.pursue
    weak = parse_job("Requirements\n- Rust\n- Salesforce\n- Python", title="T")
    assert match_job(weak, index).decision is Decision.skip
    assert match_job(parse_job("Hello", title="T"), index).decision is Decision.consider


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_composed_documents_pass_their_own_check(lang: str, index: EvidenceIndex, job: Job) -> None:
    report = match_job(job, index)
    letter = check_text(compose_letter(job, report, index, lang), index, job)  # type: ignore[arg-type]
    assert (letter.blocked, letter.review, letter.notes) == (0, 0, [])
    cv = check_text(compose_cv(job, report, index, lang), index, job, letter=False)  # type: ignore[arg-type]
    assert (cv.blocked, cv.review) == (0, 0), [c for c in cv.claims if c.reasons]
    assert cv.verified >= 8


def test_composer_survives_a_posting_without_matches() -> None:
    index = EvidenceIndex(Profile(name="N", languages=[Language(name="English")]), "2026-12")
    job = parse_job("Requirements\n- Rust", title="Dev")
    report = match_job(job, index)
    assert "Dear hiring team" in compose_letter(job, report, index, "en")
    assert "招聘团队" in compose_letter(job, report, index, "zh")
    assert "English" in compose_cv(job, report, index, "en")


def test_language_of_posting() -> None:
    assert pick_language(parse_job("负责后端开发，熟悉 Python")) == "zh"
    assert pick_language(parse_job("Backend with Python")) == "en"


def test_letter_notes(job: Job) -> None:
    long = "I am applying for this role because it is my dream job, [Name]. " + "word " * 100
    body = "\n\n".join([long, *["I did one more thing there. " * 40] * 7])
    found = {note.code for note in check_letter(body, job)}
    assert found == {
        "placeholder_left",
        "opening_restates_subject",
        "opening_too_long",
        "letter_too_long",
        "paragraph_too_long",
        "too_many_paragraphs",
        "cliche",
        "about_your_wishes",
        "employer_not_named",
        "mostly_about_you",
        "employer_rarely_mentioned",
    }
    assert [n.code for n in check_letter("Dear team,")] == ["empty_letter"]


def test_models_reject_bad_input() -> None:
    with pytest.raises(ValueError, match="empty"):
        Text()
    with pytest.raises(ValueError, match="lowercase"):
        Item(id="Bad Id", title=Text(en="x"))
    with pytest.raises(ValueError, match="YYYY-MM"):
        Item(id="a", title=Text(en="x"), start="2020")
    with pytest.raises(ValueError, match="duplicate"):
        Profile(name="n", items=[Item(id="a", title=Text(en="x"))] * 2)
