import hashlib
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.services import audit_store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADMIN_EMAIL = "admin@example.gov"
ADMIN_PASSWORD = "StrongAdminPass123!"

BASELINE_FILES = (
    PROJECT_ROOT / "data" / "processed" / "final_features.csv",
    PROJECT_ROOT / "data" / "processed" / "measurement_conflicts.csv",
    PROJECT_ROOT / "data" / "synthetic" / "unified_health_records.csv",
    PROJECT_ROOT / "models" / "trained" / "risk_classifier.pkl",
)

VALID_CSV = """patient_id,name,district,village,cadre,domain,age,gender,haemoglobin_gdl,systolic_bp,diastolic_bp,blood_sugar_fasting,weight_kg,fundal_height_cm,anc_visits_count,visit_date,record_entry_date,source_record_id
NP001,Asha Rao,Tumkur,Arasikere,ASHA,maternal,24,F,8.5,110,80,90,52,28,3,2026-01-02,2026-01-03,SRC1
NP001,Asha Rao,Tumkur,Arasikere,PHC,maternal,24,F,11.2,118,82,92,53,29,4,2026-01-04,2026-01-04,SRC2
"""

SECOND_CSV = """patient_id,name,district,village,cadre,domain,age,gender,haemoglobin_gdl,systolic_bp,diastolic_bp,blood_sugar_fasting,weight_kg,fundal_height_cm,anc_visits_count,visit_date,record_entry_date,source_record_id
NP002,Lakshmi Devi,Mandya,Maddur,ANM,child,7,F,,,,,,,2026-02-01,2026-02-02,SRC3
"""

MISSING_CADRE_CSV = """patient_id,name,district,village,domain,haemoglobin_gdl
NP003,Test Patient,Hassan,Belur,maternal,10.1
"""

INVALID_ROW_CSV = """patient_id,name,district,village,cadre,domain,haemoglobin_gdl
NP004,Valid Patient,Hassan,Belur,ASHA,maternal,10.1
,Missing Id,Hassan,Belur,ASHA,maternal,9.8
"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    monkeypatch.setenv("AUDIT_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    monkeypatch.setenv("INTAKE_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    monkeypatch.setenv("INTAKE_DIR", str(tmp_path / "intake"))
    monkeypatch.setenv("AUTH_BOOTSTRAP_EMAIL", ADMIN_EMAIL)
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(audit_store, "AUDIT_LOG", Path(tmp_path / "audit.csv"))
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client


def sign_in(client, email=ADMIN_EMAIL, password=ADMIN_PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def upload(client, text, filename="new_patients.csv"):
    return client.post(
        "/intake/uploads",
        files={"file": (filename, text.encode("utf-8"), "text/csv")},
    )


def wait_for_upload(client, upload_id, timeout=30):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        response = client.get(f"/intake/uploads/{upload_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in {"completed", "failed", "validation_failed"}:
            return last
        time.sleep(0.1)
    raise AssertionError(f"Upload did not finish in time: {last}")


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_valid_upload_validates_maps_processes_and_preserves_baseline(client, tmp_path):
    assert sign_in(client).status_code == 200
    before = {path: file_hash(path) for path in BASELINE_FILES}

    response = upload(client, VALID_CSV)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "awaiting_mapping"
    assert created["row_count"] == 2
    assert created["suggested_mapping"]["patient_id"] == "patient_id"
    assert created["suggested_mapping"]["haemoglobin_gdl"] == "haemoglobin_gdl"

    upload_id = created["upload_id"]
    process = client.post(
        f"/intake/uploads/{upload_id}/process",
        json={"mapping": created["suggested_mapping"]},
    )
    assert process.status_code == 202, process.text
    assert process.json()["status"] == "queued"

    completed = wait_for_upload(client, upload_id)
    assert completed["status"] == "completed", completed
    results = completed["results"]
    assert results["rows_processed"] == 2
    assert results["unique_patients"] == 1
    assert results["patients_with_conflicts"] == 1
    labels = {item["label"] for item in results["conflict_type_counts"]}
    assert "haemoglobin_conflict" in labels
    assert results["resolved_patients"] == 1

    workspace = tmp_path / "intake" / upload_id
    assert (workspace / "source.csv").is_file()
    assert (workspace / "data" / "synthetic" / "unified_health_records.csv").is_file()
    assert (workspace / "data" / "processed" / "standardized_records.csv").is_file()
    assert (workspace / "data" / "processed" / "linked_records.csv").is_file()
    assert (workspace / "data" / "processed" / "measurement_conflicts.csv").is_file()
    assert (workspace / "data" / "processed" / "resolved_all_records.csv").is_file()

    artifact = client.get(
        f"/intake/uploads/{upload_id}/artifacts/measurement_conflicts.csv"
    )
    assert artifact.status_code == 200
    assert "patient_id" in artifact.text

    after = {path: file_hash(path) for path in BASELINE_FILES}
    assert before == after


def test_custom_column_mapping_is_honored_for_processing(client):
    assert sign_in(client).status_code == 200
    custom_csv = """PID,Person,District Name,Village Name,Source,Hb,BP Sys,Wt,ANC
NP010,Custom Patient,Hassan,Belur,ASHA,9.5,112,50,2
"""
    created = upload(client, custom_csv, filename="custom_headers.csv").json()
    mapping = {
        "patient_id": "PID",
        "name": "Person",
        "district": "District Name",
        "village": "Village Name",
        "cadre": "Source",
        "haemoglobin_gdl": "Hb",
        "systolic_bp": "BP Sys",
        "weight_kg": "Wt",
        "anc_visits_count": "ANC",
    }
    process = client.post(
        f"/intake/uploads/{created['upload_id']}/process",
        json={"mapping": mapping, "default_domain": "maternal"},
    )
    assert process.status_code == 202, process.text
    completed = wait_for_upload(client, created["upload_id"])
    assert completed["status"] == "completed", completed
    standardized = completed["results"]["preview"]["standardized"]
    assert standardized[0]["patient_id"] == "NP010"
    assert standardized[0]["name"] == "Custom Patient"
    assert standardized[0]["district"] == "Hassan"


def test_invalid_missing_required_field_is_reported_and_not_processed(client):
    assert sign_in(client).status_code == 200
    response = upload(client, MISSING_CADRE_CSV)
    assert response.status_code == 201, response.text
    created = response.json()
    assert "cadre" in created["validation"]["missing_required_fields"]

    process = client.post(
        f"/intake/uploads/{created['upload_id']}/process",
        json={"mapping": created["suggested_mapping"]},
    )
    assert process.status_code == 422, process.text
    detail = process.json()["detail"]
    assert "cadre" in detail["missing_required_fields"]

    stored = client.get(f"/intake/uploads/{created['upload_id']}").json()
    assert stored["status"] == "validation_failed"
    assert "cadre" in stored["validation"]["missing_required_fields"]


def test_invalid_row_is_rejected_with_row_level_errors(client):
    assert sign_in(client).status_code == 200
    created = upload(client, INVALID_ROW_CSV).json()
    process = client.post(
        f"/intake/uploads/{created['upload_id']}/process",
        json={"mapping": created["suggested_mapping"]},
    )
    assert process.status_code == 422, process.text
    detail = process.json()["detail"]
    assert detail["invalid_rows"]
    assert detail["invalid_rows"][0]["row"] == 3


def test_upload_rejects_non_csv_and_empty_files(client):
    assert sign_in(client).status_code == 200
    non_csv = client.post(
        "/intake/uploads",
        files={"file": ("records.txt", b"patient_id,name", "text/plain")},
    )
    assert non_csv.status_code == 422
    empty = client.post(
        "/intake/uploads",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty.status_code == 422


def test_permission_denial_for_analyst_upload_and_process(client):
    assert sign_in(client).status_code == 200
    created = upload(client, VALID_CSV).json()
    assert client.post(
        "/auth/users",
        json={
            "email": "analyst@example.gov",
            "password": "StrongAnalystPass123!",
            "name": "Data Analyst",
            "role": "analyst",
        },
    ).status_code == 201

    client.post("/auth/logout")
    assert sign_in(client, "analyst@example.gov", "StrongAnalystPass123!").status_code == 200

    assert upload(client, VALID_CSV).status_code == 403
    assert client.post(
        f"/intake/uploads/{created['upload_id']}/process",
        json={"mapping": created["suggested_mapping"]},
    ).status_code == 403
    assert client.get("/intake/uploads").status_code == 200
    assert client.get(f"/intake/uploads/{created['upload_id']}").status_code == 200


def test_two_uploads_use_separate_workspaces(client, tmp_path):
    assert sign_in(client).status_code == 200

    first = upload(client, VALID_CSV).json()
    second = upload(client, SECOND_CSV).json()
    assert first["upload_id"] != second["upload_id"]

    for item in (first, second):
        response = client.post(
            f"/intake/uploads/{item['upload_id']}/process",
            json={"mapping": item["suggested_mapping"]},
        )
        assert response.status_code == 202, response.text

    first_done = wait_for_upload(client, first["upload_id"])
    second_done = wait_for_upload(client, second["upload_id"])
    assert first_done["status"] == "completed"
    assert second_done["status"] == "completed"

    first_workspace = tmp_path / "intake" / first["upload_id"]
    second_workspace = tmp_path / "intake" / second["upload_id"]
    assert first_workspace != second_workspace
    assert first_workspace.is_dir()
    assert second_workspace.is_dir()

    first_patients = {
        row["patient_id"] for row in first_done["results"]["preview"]["standardized"]
    }
    second_patients = {
        row["patient_id"] for row in second_done["results"]["preview"]["standardized"]
    }
    assert first_patients == {"NP001"}
    assert second_patients == {"NP002"}
    assert first_done["results"]["unique_patients"] == 1
    assert second_done["results"]["unique_patients"] == 1
