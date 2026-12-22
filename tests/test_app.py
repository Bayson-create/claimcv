from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient

from claimcv import cli, profile_io, sources
from claimcv.api import create_app
from claimcv.config import ModelSettings, model_from_env
from claimcv.core.models import Item, Text
from claimcv.llm import MAX_ROUNDS, ModelError, Writer
from claimcv.profile_io import ProfileError, add_item, drop_fact, drop_item, edit_item, parse_profile, set_fact
from claimcv.service import Service, ServiceError
from claimcv.store import ConflictError, Store

LOCALES = Path(cli.__file__).parent / "locales"
FIRST = 3  # the newest demo job, which already has a letter


# ---------------------------------------------------------------- API


def test_demo_jobs_are_ranked(client: TestClient) -> None:
    rows = client.get("/api/jobs").json()
    assert [r["decision"] for r in rows] == ["pursue", "consider", "skip"]
    assert rows[0]["org"] == "Norrland Grid"


def test_job_page_shows_every_verdict(client: TestClient) -> None:
    letter = client.get(f"/api/jobs/{FIRST}").json()["drafts"]["letter"]
    assert letter["report"]["blocked"] and letter["report"]["review"] and letter["report"]["verified"]
    for claim in letter["report"]["claims"]:
        assert letter["text"][claim["start"] : claim["end"]].startswith(claim["text"][:5])


def test_export_needs_an_explicit_recorded_override(client: TestClient, service: Service) -> None:
    refused = client.get(f"/api/jobs/{FIRST}/letter/export?format=md")
    assert (refused.status_code, refused.json()["code"]) == (409, "blocked_claims")
    assert service.store.events(FIRST)[-1]["kind"] == "status"
    allowed = client.get(f"/api/jobs/{FIRST}/letter/export?format=md&acknowledge=true")
    assert allowed.status_code == 200
    assert "attachment" in allowed.headers["content-disposition"]
    assert service.store.events(FIRST)[-1]["kind"] == "export_override"


def test_edit_check_and_version_conflict(client: TestClient) -> None:
    url = f"/api/jobs/{FIRST}/letter"
    text = "Dear team,\n\nI cut median alert latency from 9 minutes to 40 seconds."
    saved = client.put(url, json={"text": text, "base_version": 1}).json()["drafts"]["letter"]
    assert (saved["version"], saved["author"], saved["report"]["blocked"]) == (2, "you", 0)
    stale = client.put(url, json={"text": "old window", "base_version": 1})
    assert (stale.status_code, stale.json()["code"]) == (409, "changed_elsewhere")
    assert [v["version"] for v in client.get(f"{url}/versions").json()] == [2, 1]


def test_composed_drafts_have_nothing_blocked(client: TestClient) -> None:
    for job_id in (1, 2, 3):
        for kind in ("letter", "cv"):
            draft = client.get(f"/api/jobs/{job_id}").json()["drafts"][kind]
            for lang in ("en", "zh"):
                body = {"lang": lang, "base_version": draft["version"] if draft else 0}
                draft = client.post(f"/api/jobs/{job_id}/{kind}/write", json=body).json()["drafts"][kind]
                assert draft["report"]["blocked"] == 0, draft["report"]
                assert draft["report"]["review"] == 0, (job_id, kind, lang, draft["report"])
                assert "[[" not in draft["text"]


def test_exports(client: TestClient) -> None:
    client.post("/api/jobs/2/cv/write", json={"lang": "en", "base_version": 0})
    page = client.get("/api/jobs/2/cv/export?format=html").text
    assert "<h1>Mira Halvorsen</h1>" in page and "<ul><li>" in page and "<script" not in page
    raw = client.get("/api/jobs/2/cv/export?format=docx").content
    assert "Mira Halvorsen" in Document(io.BytesIO(raw)).paragraphs[0].text
    assert client.get("/api/jobs/1/cv/export").json()["code"] == "no_draft"


def test_html_export_escapes(client: TestClient) -> None:
    text = "Dear team,\n\n<img src=x onerror=alert(1)> I used Kafka."
    client.put("/api/jobs/1/letter", json={"text": text, "base_version": 0})
    page = client.get("/api/jobs/1/letter/export?format=html&acknowledge=true").text
    assert "<img" not in page and "&lt;img" in page


def test_jobs_can_be_added_changed_and_deleted(client: TestClient) -> None:
    body = {"text": "Requirements\n- Python", "title": "Dev", "org": "Acme"}
    job_id = client.post("/api/jobs", json=body).json()["id"]
    assert client.post("/api/jobs", json=body).json()["id"] == job_id
    assert client.patch(f"/api/jobs/{job_id}", json={"status": "applied"}).json()["status"] == "applied"
    assert client.patch(f"/api/jobs/{job_id}", json={"status": "nope"}).status_code == 422
    assert client.delete(f"/api/jobs/{job_id}").status_code == 204
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
    assert client.delete(f"/api/jobs/{job_id}").status_code == 404
    assert client.patch(f"/api/jobs/{job_id}", json={"status": "applied"}).status_code == 404


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"text": " "}, "posting_empty"),
        ({"text": "x", "url": "javascript:alert(1)"}, "link_invalid"),
        ({"text": "x", "surprise": 1}, "request_invalid"),
    ],
)
def test_bad_jobs(client: TestClient, body: dict[str, Any], code: str) -> None:
    assert client.post("/api/jobs", json=body).json()["code"] == code


def test_profile_errors_point_at_the_problem(client: TestClient) -> None:
    good = client.get("/api/profile").json()
    assert good["facts"] >= 7 and good["years"] == pytest.approx(6.4)
    bad = client.put("/api/profile", json={"source": "name: A\nitems: [", "base_version": 1}).json()
    assert bad["code"] == "profile_not_yaml" and bad["line"]
    invalid = client.put("/api/profile", json={"source": "name: A\nitems:\n  - id: X", "base_version": 1})
    assert invalid.json()["detail"].startswith("items.0.")
    saved = client.put("/api/profile", json={"source": good["source"] + "\n", "base_version": 1})
    assert saved.json()["version"] == 2
    assert client.put("/api/profile", json={"source": good["source"], "base_version": 1}).status_code == 409


def test_resume_import_does_not_save(client: TestClient) -> None:
    answer = client.post("/api/profile/import", json={"resume": json.dumps(RESUME)})
    assert "Cut cost by 5%" in answer.json()["source"]
    assert client.get("/api/profile").json()["version"] == 1
    assert client.post("/api/profile/import", json={"resume": "x"}).json()["code"] == "resume_not_json"


def test_other_sites_cannot_reach_the_api(client: TestClient) -> None:
    assert client.get("/api/jobs", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/jobs", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/jobs", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/jobs", headers={"Origin": "http://testserver"}).status_code == 200


def test_request_limits_and_headers(client: TestClient) -> None:
    assert client.post("/api/check", content=b"x" * 1_000_001).status_code == 413
    assert client.post("/api/check", content=iter([b"{}"])).status_code == 411
    headers = client.get("/api/state").headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_static_files_stay_inside_their_folder(client: TestClient) -> None:
    for path in ("/../api.py", "/%2e%2e/api.py", "/..%5capi.py", "/api/unknown"):
        assert client.get(path).status_code == 404


def test_empty_database_asks_for_evidence(tmp_path: Path) -> None:
    client = TestClient(create_app(Service(Store(tmp_path / "new.db"))))
    assert client.get("/api/jobs").json() == []
    job_id = client.post("/api/jobs", json={"text": "Requirements\n- Python"}).json()["id"]
    body = {"lang": "en", "base_version": 0}
    assert client.post(f"/api/jobs/{job_id}/letter/write", json=body).json()["code"] == "no_evidence"


# ---------------------------------------------------------------- store


def test_store_refuses_a_newer_database(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "x.db"
    Store(path)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(RuntimeError, match="99"):
        Store(path)


def test_failed_write_changes_nothing(service: Service) -> None:
    before = service.store.draft_versions(FIRST, "letter")
    with pytest.raises(ConflictError):
        service.store.save_draft(FIRST, "letter", "x", "you", 7)
    assert service.store.draft_versions(FIRST, "letter") == before


def test_demo_never_overwrites_real_data(service: Service) -> None:
    before = service.store.profile_source()
    service.load_demo()
    assert service.store.profile_source() == before
    assert len(service.store.jobs()) == 3


# ---------------------------------------------------------------- job boards

GOOD = "&lt;h3&gt;Requirements&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;Python and Kafka&lt;/li&gt;&lt;/ul&gt;"
PAYLOADS: dict[str, Any] = {
    "boards-api.greenhouse.io": {
        "jobs": [
            {
                "title": "Dev",
                "content": GOOD,
                "absolute_url": "https://x.example/1",
                "location": {"name": "Oslo"},
            },
            {"title": "Nurse", "content": GOOD.replace("Python and Kafka", "Salesforce"), "absolute_url": "x"},
        ]
    },
    "api.lever.co": [
        {
            "text": "Dev",
            "descriptionPlain": "Hi",
            "lists": [{"text": "Requirements", "content": "<li>Python</li>"}],
            "hostedUrl": "https://x.example/2",
        }
    ],
    "api.ashbyhq.com": {
        "jobs": [
            {
                "title": "Dev",
                "descriptionHtml": "<h2>Requirements</h2><li>Python</li>",
                "jobUrl": "https://x.example/3",
            },
            {"title": "Hidden", "isListed": False},
        ]
    },
}


def fake_boards(seen: list[str]) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if "missing" in request.url.path:
            return httpx.Response(404)
        if "moved" in request.url.path:
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/"})
        return httpx.Response(200, json=PAYLOADS[request.url.host])

    return httpx.Client(transport=httpx.MockTransport(answer))


@pytest.mark.parametrize(
    ("address", "count"),
    [
        ("https://boards.greenhouse.io/acme/jobs/1", 2),
        ("https://jobs.lever.co/acme", 1),
        ("ashby:acme", 1),
    ],
)
def test_boards(address: str, count: int) -> None:
    jobs = sources.fetch_board(sources.parse_board(address), "Acme", fake_boards([]))
    assert len(jobs) == count
    assert jobs[0].requirements[0].text.startswith("Python")
    assert all(job.url.startswith("https://") or not job.url for job in jobs)


@pytest.mark.parametrize(
    "address",
    ["http://localhost:22", "https://evil.example/boards.greenhouse.io/x", "greenhouse:../../x", "file:x", ""],
)
def test_only_known_boards_are_contacted(address: str) -> None:
    with pytest.raises(sources.SourceError):
        sources.parse_board(address)


def test_board_failures_have_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    for name, code in (("missing", "board_not_found"), ("moved", "board_unavailable")):
        with pytest.raises(sources.SourceError, match=code):
            sources.fetch_board(sources.Board("lever", name), "A", fake_boards(seen))
    assert set(seen) == {"api.lever.co"}, "a redirect was followed"
    monkeypatch.setattr(sources, "MAX_BYTES", 10)
    with pytest.raises(sources.SourceError, match="board_too_large"):
        sources.fetch_board(sources.Board("lever", "acme"), "A", fake_boards(seen))
    with pytest.raises(sources.SourceError, match="board_not_recognised"):
        sources.fetch_board(sources.Board("other", "acme"), "A", fake_boards(seen))


def test_scan_keeps_matches_and_your_status(
    client: TestClient, service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = sources.fetch_board
    monkeypatch.setattr("claimcv.service.fetch_board", lambda b, org: real(b, org, fake_boards([])))
    source = client.post("/api/sources", json={"board": "greenhouse:acme", "org": "Acme"}).json()["id"]
    assert client.post(f"/api/sources/{source}/scan").json() == {"seen": 2, "added": 1}
    job_id = max(row["id"] for row in client.get("/api/jobs").json())
    client.patch(f"/api/jobs/{job_id}", json={"status": "applied"})
    assert service.scan() == {"seen": 2, "added": 0}
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "applied"
    assert client.get("/api/sources").json()[0]["scanned_at"]
    assert client.delete(f"/api/sources/{source}").status_code == 204
    assert client.delete(f"/api/sources/{source}").status_code == 404
    assert client.post("/api/sources", json={"board": "nope"}).json()["code"] == "board_not_recognised"


# ---------------------------------------------------------------- model


def writer(answers: list[Any], requests: list[dict[str, Any]]) -> Writer:
    def answer(request: httpx.Request) -> httpx.Response:
        requests.append({"body": json.loads(request.content), "auth": request.headers.get("authorization")})
        item = answers[min(len(requests), len(answers)) - 1]
        if isinstance(item, int):
            return httpx.Response(item, text="secret-key echoed by a proxy")
        return httpx.Response(200, json={"choices": [{"message": {"content": item}}]})

    settings = ModelSettings("https://llm.example/v1", "test-model", "secret-key")
    return Writer(settings, httpx.Client(transport=httpx.MockTransport(answer)))


GOOD_LETTER = (
    "Dear Norrland Grid team,\n\nI cut median alert latency from 9 minutes to 40 seconds. [[tidewatch.1]]\n\n"
    "Kind regards,\n{{name}}"
)
BAD_LETTER = GOOD_LETTER.replace("40 seconds", "4 seconds")


def write(service: Service, answers: list[Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    requests: list[dict[str, Any]] = []
    service.writer = writer(answers, requests)
    service.write(FIRST, "letter", "en", 1, use_model=True)
    return service.job(FIRST)["drafts"]["letter"], requests


def test_model_violations_are_sent_back_and_fixed(service: Service) -> None:
    draft, requests = write(service, [BAD_LETTER, GOOD_LETTER])
    assert len(requests) == 2
    assert "4 seconds" in requests[1]["body"]["messages"][-1]["content"]
    assert draft["author"] == "model" and draft["report"].blocked == 0
    assert "Mira Halvorsen" in draft["text"]


def test_remaining_violations_are_shown(service: Service) -> None:
    draft, requests = write(service, [BAD_LETTER])
    assert len(requests) == MAX_ROUNDS
    assert draft["report"].blocked == 1


def test_contact_details_never_reach_the_model(service: Service) -> None:
    _, requests = write(service, [GOOD_LETTER])
    profile = service.index().profile
    sent = json.dumps(requests[0]["body"], ensure_ascii=False)
    for private in (profile.name, profile.email, profile.phone):
        assert private and private not in sent


@pytest.mark.parametrize(
    ("status", "code"), [(401, "model_refused_key"), (500, "model_unavailable"), ("  ", "model_empty_answer")]
)
def test_model_errors_do_not_leak(service: Service, status: Any, code: str) -> None:
    service.writer = writer([status], [])
    client = TestClient(create_app(service))
    body = {"lang": "en", "base_version": 1, "use_model": True}
    answer = client.post(f"/api/jobs/{FIRST}/letter/write", json=body)
    assert (answer.status_code, answer.json()) == (502, {"code": code})
    assert "secret-key" not in client.get("/api/state").text


def test_model_settings(monkeypatch: pytest.MonkeyPatch, service: Service) -> None:
    monkeypatch.delenv("CLAIMCV_LLM_BASE_URL", raising=False)
    assert model_from_env() is None
    with pytest.raises(ServiceError, match="model_not_configured"):
        service.write(FIRST, "letter", "en", 1, use_model=True)
    monkeypatch.setenv("CLAIMCV_LLM_BASE_URL", "http://localhost:11434/v1/")
    monkeypatch.setenv("CLAIMCV_LLM_MODEL", "local")
    monkeypatch.setenv("CLAIMCV_LLM_API_KEY", "secret-key")
    settings = model_from_env()
    assert settings and settings.is_local and "secret-key" not in repr(settings)
    monkeypatch.setenv("CLAIMCV_LLM_BASE_URL", "http://llm.example/v1")
    with pytest.raises(ValueError, match="https"):
        model_from_env()


def test_model_bad_json_is_unavailable() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text="<html>")))
    with pytest.raises(ModelError, match="model_unavailable"):
        Writer(ModelSettings("https://x.example", "m"), client)._complete([])


# ---------------------------------------------------------------- files, locales, command line

RESUME = {
    "basics": {"name": "Ada", "email": "a@example.com", "location": {"city": "London", "countryCode": "GB"}},
    "work": [
        {"name": "Acme", "position": "Engineer", "startDate": "2020-02-01", "highlights": ["Cut cost by 5%"]},
        {"name": "Acme", "position": "Intern", "startDate": "2019", "endDate": "2019-12", "summary": "Helped"},
        {},
    ],
    "education": [{"institution": "UCL", "area": "Maths", "studyType": "BSc"}],
    "skills": [{"name": "Backend", "keywords": ["Python"]}],
    "languages": [{"language": "English", "fluency": "Native"}],
}


def test_json_resume_import() -> None:
    profile = profile_io.parse_profile(profile_io.from_json_resume(json.dumps(RESUME)))
    assert [item.id for item in profile.items] == ["acme", "acme-2", "ucl", "skills"]
    assert profile.items[0].end == "present"
    assert profile.location == "London, GB"
    with pytest.raises(profile_io.ProfileError):
        profile_io.from_json_resume("[]")


@pytest.mark.parametrize(
    "source",
    ["a: &x [1]\nb: *x", "!!python/object/apply:os.system ['x']", "- 1", "x" * 400_001],
)
def test_hostile_yaml_is_refused(source: str) -> None:
    with pytest.raises(profile_io.ProfileError):
        profile_io.parse_profile(source)


def flat(value: Any, path: str = "") -> dict[str, str]:
    if isinstance(value, str):
        return {path: value}
    return {k: v for key, item in value.items() for k, v in flat(item, f"{path}.{key}").items()}


def test_locales_match() -> None:
    en, zh = (flat(json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))) for lang in ("en", "zh"))
    assert en.keys() == zh.keys()
    for key, text in en.items():
        assert set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", zh[key])), key


def test_every_code_has_a_message() -> None:
    en = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
    package = LOCALES.parent
    core = "".join(p.read_text(encoding="utf-8") for p in (package / "core").glob("*.py"))
    reasons = set(re.findall(r'Verdict\.(?:review|blocked), "([a-z_]+)"', core))
    notes = set(re.findall(r'Note\(code="([a-z_]+)"', core))
    assert len(reasons) > 10 and reasons <= en["reasons"].keys()
    assert notes == en["notes"].keys()
    outer = "".join(p.read_text(encoding="utf-8") for p in package.glob("*.py"))
    raised = set(
        re.findall(r'(?:ServiceError|SourceError|ModelError|ProfileError|_error)\(\s*"([a-z_]+)"', outer)
    )
    assert len(raised) > 15 and raised <= en["errors"].keys()


@pytest.fixture
def files(tmp_path: Path) -> dict[str, str]:
    demo = Path(cli.__file__).parent / "demo"
    letter = tmp_path / "good.md"
    letter.write_text("I cut median alert latency from 9 minutes to 40 seconds.", encoding="utf-8")
    vague = tmp_path / "vague.md"
    vague.write_text("I am good with people.", encoding="utf-8")
    job = tmp_path / "job.txt"
    job.write_text("Requirements\n- Kafka\n- Rust", encoding="utf-8")
    resume = tmp_path / "resume.json"
    resume.write_text(json.dumps(RESUME), encoding="utf-8")
    return {
        "bad": str(demo / "letter.md"),
        "good": str(letter),
        "vague": str(vague),
        "evidence": str(demo / "profile.yaml"),
        "job": str(job),
        "resume": str(resume),
        "out": str(tmp_path / "out.yaml"),
    }


def test_check_command(files: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    evidence = ["--evidence", files["evidence"]]
    assert cli.main(["--lang", "en", "check", files["good"], *evidence]) == 0
    assert "1 verified" in capsys.readouterr().out
    assert cli.main(["--lang", "zh", "check", files["bad"], *evidence]) == 1
    assert "证据里没有" in capsys.readouterr().out
    assert cli.main(["check", files["vague"], *evidence]) == 0
    assert cli.main(["check", files["vague"], *evidence, "--strict"]) == 1
    capsys.readouterr()
    assert cli.main(["check", files["good"], *evidence, "--job", files["job"], "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["verified"] == 1


def test_match_and_import_commands(files: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--lang", "en", "match", files["job"], "--evidence", files["evidence"]]) == 0
    assert "Gap: Rust" in capsys.readouterr().out
    assert cli.main(["match", files["job"], "--evidence", files["evidence"], "--format", "json"]) == 0
    assert cli.main(["import-resume", files["resume"], files["out"]]) == 0
    assert cli.main(["import-resume", files["resume"], files["out"]]) == 2


def test_command_errors(
    files: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CLAIMCV_HOME", str(tmp_path / "home"))
    assert cli.main(["check", "missing.md", "--evidence", files["evidence"]]) == 2
    assert cli.main(["check", files["good"], "--evidence", files["job"]]) == 2
    assert cli.main(["--lang", "en", "scan"]) == 2
    assert "Add evidence first" in capsys.readouterr().err
    assert cli.main(["serve", "--host", "192.0.2.1"]) == 2


def test_serve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("CLAIMCV_HOME", str(tmp_path))
    started: list[dict[str, Any]] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: started.append(options))
    assert cli.main(["serve", "--demo", "--no-browser", "--port", "8756"]) == 0
    assert started[0]["host"] == "127.0.0.1"
    assert "http://localhost:8756/" in capsys.readouterr().out
    assert (tmp_path / "demo.db").exists() and not (tmp_path / "claimcv.db").exists()


LAYOUTS = {
    "block": """\
name: A
items:
  - id: acme # my first job
    title: Engineer
    facts:
      - Built a queue. # true

  # later
  - id: other
    title: Lead
""",
    "same indent": """\
name: A
items:
- id: acme
  title: Engineer
  facts:
  - en: Built a queue.
    zh: 做了一个队列。
  skills: [Go]
""",
    "folded": """\
name: A
items:
  - id: acme
    title: Engineer
    facts:
      - >
        Built a
        queue.
""",
    "flow": """\
name: A
items:
  - id: acme
    title: Engineer
    facts: ["Built a queue."]
    skills: [Go]
""",
    "missing": """\
name: A
items:
  - id: acme
    title: Engineer
    org: Acme""",
}


NEW = Text(en='Cut "errors": 31% # not a comment', zh="错误减少 31%")


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("fact", [NEW, Text(en="Short.")])
def test_one_fact_is_added_without_touching_the_rest_of_the_file(layout: str, fact: Text) -> None:
    source = LAYOUTS[layout]
    after = set_fact(source, "acme", None, fact)
    assert parse_profile(after).items[0].facts[-1] == fact
    kept = iter(after.splitlines())
    if layout != "flow":
        assert all(line in kept for line in source.splitlines())


@pytest.mark.parametrize("layout", [name for name in LAYOUTS if name != "missing"])
@pytest.mark.parametrize("fact", [NEW, Text(zh="短")])
def test_one_fact_is_replaced(layout: str, fact: Text) -> None:
    after = set_fact(LAYOUTS[layout], "acme", 1, fact)
    assert parse_profile(after).items[0].facts == [fact]
    assert ("# later" in after) == ("# later" in LAYOUTS[layout])
    assert ("# true" in after) == ("# true" in LAYOUTS[layout])


@pytest.mark.parametrize(
    ("source", "item", "position"),
    [
        (LAYOUTS["block"], "nobody", None),
        (LAYOUTS["block"], "acme", 2),
        ("name: A\nitems: [{id: acme, title: Engineer}]\n", "acme", None),
    ],
)
def test_a_fact_that_cannot_be_placed_is_refused(source: str, item: str, position: int | None) -> None:
    with pytest.raises(ProfileError, match="fact_not_placed"):
        set_fact(source, item, position, NEW)


def test_adding_a_fact_settles_the_sentence(client: TestClient) -> None:
    profile = client.get("/api/profile").json()
    assert profile["disagree"] == []
    item = profile["profile"]["items"][0]["id"]
    text = "I cut parser crashes by 37%."
    assert client.post("/api/check", json={"text": text}).json()["blocked"] == 1
    body = {"item": item, "en": "Cut parser crashes by 37%.", "base_version": profile["version"]}
    assert client.put("/api/profile/facts", json={**body, "en": " "}).json()["code"] == "fact_empty"
    saved = client.put("/api/profile/facts", json=body).json()
    assert client.post("/api/check", json={"text": text}).json()["verified"] == 1
    assert client.put("/api/profile/facts", json=body).status_code == 409
    # Only the English version is corrected later: the old figure must not stay verified.
    position = len(saved["profile"]["items"][0]["facts"])
    stale = {**body, "position": position, "en": "Cut parser crashes by 35%.", "zh": "解析器崩溃减少 37%。"}
    after = client.put("/api/profile/facts", json={**stale, "base_version": saved["version"]}).json()
    assert after["disagree"] == [f"{item}.{position}"]
    report = client.post("/api/check", json={"text": text}).json()
    assert report["claims"][0]["reasons"][0]["code"] == "languages_disagree"


def test_job_details_are_read_from_the_posting_and_can_be_corrected(client: TestClient) -> None:
    for posting, title, org, place in (
        (
            "Platform Engineer at Fjord Labs, Oslo\nRequirements\n- Go",
            "Platform Engineer",
            "Fjord Labs",
            "Oslo",
        ),
        ("青禾科技招聘：后端工程师\n工作地点：杭州\n任职要求\n- 熟悉 Go", "后端工程师", "青禾科技", "杭州"),
        ("Engineering at scale\nWe build things.", "Engineering at scale", "", ""),
    ):
        job_id = client.post("/api/jobs", json={"text": posting}).json()["id"]
        job = client.get(f"/api/jobs/{job_id}").json()["job"]
        assert (job["title"], job["org"], job["location"]) == (title, org, place)
    fixed = client.put(f"/api/jobs/{job_id}", json={"title": "Engineer", "org": "Bolt"}).json()
    assert (fixed["job"]["title"], fixed["job"]["org"]) == ("Engineer", "Bolt")
    assert client.put(f"/api/jobs/{job_id}", json={"title": " "}).status_code == 422


def test_a_fact_in_the_other_script_keeps_its_language() -> None:
    fact = Text(en="Integrated 微信 login.")
    assert parse_profile(set_fact(LAYOUTS["block"], "acme", None, fact)).items[0].facts[-1] == fact


@pytest.mark.parametrize("layout", [name for name in LAYOUTS if name != "missing"])
def test_a_fact_is_removed(layout: str) -> None:
    two = set_fact(LAYOUTS[layout], "acme", None, NEW)
    for position in (1, 2):
        assert len(parse_profile(drop_fact(two, "acme", position)).items[0].facts) == 1
    assert parse_profile(drop_fact(two, "acme", 1)).items[0].facts == [NEW]
    if layout != "flow":
        assert parse_profile(drop_fact(LAYOUTS[layout], "acme", 1)).items[0].facts == []


def test_items_are_added_changed_and_removed() -> None:
    first = Item(id="new", title=Text(en="Nurse"), org=Text(en="St. Olaf: Ward"), start="2020-01", facts=[NEW])
    source = add_item("", first, 'Ada "A" Berg')
    assert parse_profile(source).name == 'Ada "A" Berg'
    assert parse_profile(source).items[0].id == "st-olaf-ward"
    source = source.replace("start: 2020-01", "start: 2020-01  # contract").replace("items:", "# mine\nitems:")
    source = add_item(source, Item(id="new", title=Text(zh="志愿者"), kind="other"))
    assert [i.id for i in parse_profile(source).items] == ["st-olaf-ward", "item"]
    new = {
        "title": Text(en="Head nurse", zh="护士长"),
        "org": None,
        "start": "2019-05",
        "skills": ["ICU", "C#"],
    }
    changed = parse_profile(source).items[0].model_copy(update=new)
    after = edit_item(source, changed)
    assert parse_profile(after).items[0] == changed
    assert "2019-05  # contract" in after and "# mine" in after
    assert edit_item(after, changed) == after
    left = drop_item(after, "st-olaf-ward")
    assert [i.id for i in parse_profile(left).items] == ["item"]
    assert parse_profile(drop_item(left, "item")).items == []
    assert len(parse_profile(add_item(drop_item(left, "item"), first)).items) == 1


@pytest.mark.parametrize("layout", LAYOUTS)
def test_items_can_be_added_to_any_file(layout: str) -> None:
    item = Item(id="new", title=Text(en="Tutor"), end="present", start="2024-02")
    assert parse_profile(add_item(LAYOUTS[layout], item)).items[-1].title.en == "Tutor"


def test_evidence_can_be_started_without_a_file(tmp_path: Path) -> None:
    client = TestClient(create_app(Service(Store(tmp_path / "new.db"))), base_url="http://localhost")
    body = {"name": "Ada", "title": "Nurse", "facts": ["Trained 4 nurses."], "base_version": 0}
    made = client.put("/api/profile/items", json=body).json()
    assert (made["profile"]["name"], made["facts"], made["version"]) == ("Ada", 1, 1)
    dates = {"id": "nurse", "title": "Nurse", "start": "2024-01", "end": "2023-01", "base_version": 1}
    assert client.put("/api/profile/items", json=dates).json()["code"] == "dates_reversed"
    gone = client.delete("/api/profile/facts?item=nurse&position=1&base_version=1").json()
    assert gone["facts"] == 0
    assert client.delete("/api/profile/items?item=nurse&base_version=2").json()["profile"]["items"] == []
    gone = client.delete("/api/profile/items?item=nurse&base_version=3")
    assert gone.json()["code"] == "fact_not_placed"


def test_an_invalid_field_is_shown_with_its_line() -> None:
    source = "name: A\nitems:\n  - id: acme\n    title: Engineer\n    start: March\n"
    with pytest.raises(ProfileError) as caught:
        parse_profile(source)
    assert (caught.value.line, caught.value.detail) == (5, "items.0.start: March")


@pytest.mark.parametrize(
    ("text", "title", "org", "location"),
    [
        ("Data Analyst\nFjordline Analytics\n\nWe need SQL.", "Data Analyst", "Fjordline Analytics", ""),
        ("Data Analyst\nBank of Norway · Oslo\nWe need SQL.", "Data Analyst", "Bank of Norway", "Oslo"),
        ("Data Analyst\nAbout the role\nWe need SQL.", "Data Analyst", "", ""),
        ("Data Analyst\nWe need SQL and Python.", "Data Analyst", "", ""),
        ("招聘：高级后端工程师\n北岸科技有限公司\n要求", "高级后端工程师", "北岸科技有限公司", ""),
        ("岗位名称：护士长\n岗位职责", "护士长", "", ""),
        ("Position: Nurse at St. Olaf, Bergen", "Nurse", "St. Olaf", "Bergen"),
        ("招聘专员\n岗位职责", "招聘专员", "", ""),
        ("【招聘】后端工程师\n要求", "后端工程师", "", ""),
        ("Data Analyst\nBerlin, Germany\nWe need SQL.", "Data Analyst", "", "Berlin, Germany"),
        ("Data Analyst\nStockholm\nWe need SQL.", "Data Analyst", "", "Stockholm"),
        ("Data Analyst\nEindhoven\nWe need SQL.", "Data Analyst", "", "Eindhoven"),
        (
            "About the job\nHarbor Health is hiring a Senior Nurse to lead the ward.",
            "Senior Nurse",
            "Harbor Health",
            "",
        ),
        ("招聘运营\n岗位职责", "招聘运营", "", ""),
        ("Data Analyst\nAcme, Berlin\nWe need SQL.", "Data Analyst", "Acme", "Berlin"),
    ],
)
def test_the_head_of_a_posting_is_read(
    service: Service, text: str, title: str, org: str, location: str
) -> None:
    assert service.headline(text) == {"title": title, "org": org, "location": location}


def test_the_job_list_counts_open_sentences(service: Service) -> None:
    job_id = service.add_job("Nurse\nRequirements\n- Python", "", "", "", "")
    service.save_draft(job_id, "letter", "I cut costs by 88.7%.", 0)
    row = next(row for row in service.jobs() if row["id"] == job_id)
    assert (row["blocked"], row["review"]) == (1, 0)


def test_the_job_list_names_the_facts_a_letter_rests_on(service: Service) -> None:
    job_id = service.add_job("Nurse\nRequirements\n- Python", "", "", "", "")
    service.save_draft(job_id, "letter", "I reduced PostgreSQL storage cost by 38%.", 0)
    row = next(row for row in service.jobs() if row["id"] == job_id)
    cited = {f for c in service.job(job_id)["drafts"]["letter"]["report"].claims for f in c.facts}
    assert cited and set(row["facts"]) == cited
