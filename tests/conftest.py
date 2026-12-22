from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from claimcv.api import create_app
from claimcv.core.evidence import EvidenceIndex
from claimcv.core.jobs import parse_job
from claimcv.core.models import Job
from claimcv.profile_io import parse_profile
from claimcv.service import Service
from claimcv.store import Store

DEMO = Path(__file__).parent.parent / "src" / "claimcv" / "demo"


@pytest.fixture(scope="session")
def index() -> EvidenceIndex:
    return EvidenceIndex(parse_profile((DEMO / "profile.yaml").read_text(encoding="utf-8")), "2026-12")


@pytest.fixture(scope="session")
def job() -> Job:
    text = (
        "Norrland Grid keeps 300 substations online.\n\nWhat you bring\n- Python and PostgreSQL\n"
        "- Kafka or RabbitMQ\n- Kubernetes\n\nNice to have\n- Mentoring junior engineers"
    )
    return parse_job(text, title="Senior Backend Engineer", org="Norrland Grid")


@pytest.fixture
def service(tmp_path: Path) -> Service:
    demo = Service(Store(tmp_path / "test.db"), today=lambda: "2026-12")
    demo.load_demo()
    return demo


@pytest.fixture
def client(service: Service) -> TestClient:
    return TestClient(create_app(service))
