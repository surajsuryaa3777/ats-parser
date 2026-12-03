"""Browser UI: page, options, /check, and the download name."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from ats_parser.api import app as app_module
from ats_parser.config import get_settings
from ats_parser.web import friendly_label, plain_finding
from tests.conftest import ROOT

BAD = ROOT / "data" / "bad_corpus"
CORPUS = ROOT / "data" / "corpus"
PROFILES = {"bayt", "greenhouse", "icims", "linkedin", "taleo", "workday"}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(get_settings(), "api_key", None)
    yield TestClient(app_module.app)


def test_page_and_options(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "Resume ATS Checker" in page.text
    assert "http://" not in page.text and "https://" not in page.text  # no external assets
    opts = client.get("/ui/options").json()
    assert {p["id"] for p in opts["profiles"]} == PROFILES
    assert isinstance(opts["pdf_available"], bool)


def test_check_table_resume_is_fixed_by_export(client: TestClient) -> None:
    path = BAD / "b01_table.docx"
    res = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "taleo"}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["profile"] == {"id": "taleo", "name": "Oracle Taleo"}
    before = {f["rule_id"]: f for f in body["before"]["findings"]}
    assert before["L001"]["fixed"] is True
    assert "table" in before["L001"]["problem"]
    assert "L001" not in {f["rule_id"] for f in body["after"]["findings"]}
    assert body["after"]["fields_ok"] >= body["before"]["fields_ok"]
    assert all(f["status"] in {"found", "unsure", "missing"} for f in body["before"]["fields"])


def test_check_never_adds_content(client: TestClient) -> None:
    path = BAD / "b15_no_phone.docx"
    body = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "workday"}
    ).json()
    assert body["resume"]["contact"]["phone"] is None
    assert "L007" in {f["rule_id"] for f in body["after"]["findings"]}
    assert plain_finding("L007")["fixed"] is False


def test_check_then_download_docx(client: TestClient) -> None:
    path = CORPUS / "r002.pdf"
    body = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "greenhouse"}
    ).json()
    import json

    res = client.post(
        "/export",
        data={
            "resume": json.dumps(body["resume"]),
            "profile": "greenhouse",
            "format": "docx",
            "filename": "../My CV (final)-ATS",
        },
    )
    assert res.status_code == 200
    assert res.content[:2] == b"PK"
    assert 'filename="My-CV-final-ATS.greenhouse.docx"' in res.headers["content-disposition"]


def test_check_errors(client: TestClient) -> None:
    assert client.post("/check", files={"file": ("cv.exe", b"x")}).status_code == 415
    path = CORPUS / "r001.pdf"
    bad = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "nope"}
    )
    assert bad.status_code == 422


def test_friendly_label() -> None:
    assert friendly_label("work[1].company") == "Job 2: company"
    assert friendly_label("education[0].institution") == "Education 1: school"
    assert friendly_label("email") == "Email"


def test_fixed_flag_reflects_the_exported_file(client: TestClient) -> None:
    # Contact details only in the header are not read, so the export cannot carry them:
    # the page must say so rather than claim the header problem is fixed.
    path = BAD / "b05_header_contact.docx"
    body = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "workday"}
    ).json()
    l003 = next(f for f in body["before"]["findings"] if f["rule_id"] == "L003")
    assert l003["fixed"] is False
    assert "missing" in l003["fix"]
    # Non-standard headings are reported once per rule, with each heading named.
    path = BAD / "b10_headings.docx"
    body = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "workday"}
    ).json()
    (l005,) = [f for f in body["before"]["findings"] if f["rule_id"] == "L005"]
    assert len(l005["details"]) == 2
    assert l005["fixed"] is False


def test_fields_in_resume_order(client: TestClient) -> None:
    path = CORPUS / "r002.pdf"
    body = client.post(
        "/check", files={"file": (path.name, path.read_bytes())}, data={"profile": "taleo"}
    ).json()
    keys = [f["key"] for f in body["before"]["fields"]]
    assert keys[:5] == ["name", "email", "phone", "location", "work[0].title"]
    assert keys[-1] == "skills_present"
