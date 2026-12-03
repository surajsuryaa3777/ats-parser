"""API contract tests."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ats_parser.api import app as app_module
from ats_parser.config import get_settings
from ats_parser.storage import ResumeStore
from tests.conftest import CORPUS, GT, ROOT


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(get_settings(), "api_key", None)
    store = ResumeStore("sqlite://", ResumeStore.new_key())
    monkeypatch.setattr(app_module, "get_store", lambda: store)
    yield TestClient(app_module.app)


def _upload(name: str) -> dict[str, tuple[str, bytes]]:
    return {"file": (name.split("/")[-1], (CORPUS / name).read_bytes())}


def test_health_and_version(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/version").json() == {"version": "0.1.0"}


def test_api_key_required_when_set(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "api_key", SecretStr("s3cret"))
    assert client.get("/health").status_code == 200
    assert client.get("/version").status_code == 401
    assert client.get("/version", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/version", headers={"X-API-Key": "s3cret"}).status_code == 200


def test_parse_store_get_delete(client: TestClient) -> None:
    res = client.post("/parse", files=_upload("r001.pdf"), data={"store": "true"})
    assert res.status_code == 200
    body = res.json()
    assert body["results"][0]["extracted"]["name"] == "Maria Lopez"
    rid = body["stored_id"]
    assert client.get(f"/resumes/{rid}").json()["results"][0]["backend"] == "heuristic"
    assert client.delete(f"/resumes/{rid}").json() == {"deleted": rid}
    assert client.get(f"/resumes/{rid}").status_code == 404


def test_stored_data_is_encrypted_at_rest(tmp_path: object) -> None:
    store = ResumeStore("sqlite://", ResumeStore.new_key())
    rid = store.put({"email": "maria.lopez@example.com"})
    from sqlalchemy.orm import Session

    from ats_parser.storage.store import StoredResume

    with Session(store._engine) as s:
        row = s.get(StoredResume, rid)
        assert row is not None and b"maria" not in row.ciphertext


def test_lint_diff_preview(client: TestClient) -> None:
    bad = ROOT / "data" / "bad_corpus" / "b01_table.docx"
    res = client.post("/lint", files={"file": ("b01.docx", bad.read_bytes())})
    assert res.json()["rule_ids"] == ["L001"]
    truth = (GT / "r002.json").read_text()
    res = client.post("/diff", files=_upload("r002.docx"), data={"truth": truth})
    assert res.json()["summary"]["heuristic"] == "21/21 fields parsed"
    res = client.post("/preview", files=_upload("r002.docx"), data={"truth": truth})
    assert res.headers["content-type"].startswith("text/html")
    assert "21/21</b> fields parsed" in res.text
    res = client.post("/preview", files=_upload("r002.docx"), data={"format": "json"})
    assert res.json()["previews"][0]["fields_total"] > 0


def test_export_docx_and_pdf(client: TestClient) -> None:
    resume = (GT / "r004.json").read_text()
    res = client.post("/export", data={"resume": resume, "profile": "bayt", "format": "docx"})
    assert res.status_code == 200 and res.content[:2] == b"PK"
    res = client.post("/export", data={"resume": resume, "profile": "bayt", "format": "pdf"})
    assert res.status_code == 200 and res.content[:5] == b"%PDF-"


def test_errors(client: TestClient) -> None:
    assert client.post("/lint", files={"file": ("x.rtf", b"x")}).status_code == 415
    assert (
        client.post(
            "/diff", files=_upload("r001.pdf"), data={"truth": json.dumps({"bogus": 1})}
        ).status_code
        == 422
    )
    assert client.post("/export", data={"resume": "{}", "profile": "nope"}).status_code == 422
