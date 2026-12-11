import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.services import audit_store
from api.services.data_loader import CONFLICTS
from api.services.district_map import aggregate_district_map
from api.services.district_reference import UNMAPPED, canonical_district

ADMIN_EMAIL = "admin@example.gov"
ADMIN_PASSWORD = "StrongAdminPass123!"
GEOJSON_PATH = Path(__file__).resolve().parents[1] / "dashboard" / "public" / "geo" / "karnataka-districts.geojson"


def _synthetic_conflicts():
    return pd.DataFrame(
        [
            {"patient_id": "P1", "district": "Mysore", "conflict_types": "haemoglobin_conflict,blood_pressure_conflict"},
            {"patient_id": "P2", "district": "Mysore", "conflict_types": "haemoglobin_conflict"},
            {"patient_id": "P3", "district": "Tumkur", "conflict_types": "weight_conflict"},
            {"patient_id": "P4", "district": "Belgaum", "conflict_types": "blood_sugar_conflict"},
            {"patient_id": "P5", "district": "Chikkaballapur", "conflict_types": "anc_visit_conflict"},
            {"patient_id": "P6", "district": "Gulbarga", "conflict_types": "creatinine_conflict"},
            {"patient_id": "P7", "district": "Shimoga", "conflict_types": "hba1c_conflict"},
            {"patient_id": "P8", "district": "Mystery", "conflict_types": "weight_conflict"},
            {"patient_id": "P9", "district": "Mysore", "conflict_types": "no_conflict"},
        ]
    )


def test_aggregation_aliases_unmapped_and_reviewed_exclusion():
    result = aggregate_district_map(_synthetic_conflicts(), resolved_ids=["P2"])
    by_name = {item["district"]: item for item in result["districts"]}

    assert by_name["Mysuru"]["active_patients"] == 1
    assert by_name["Mysuru"]["filter_value"] == "Mysore"
    assert by_name["Tumakuru"]["active_patients"] == 1
    assert by_name["Belagavi"]["active_patients"] == 1
    assert by_name["Chikkaballapura"]["active_patients"] == 1
    assert by_name["Kalaburagi"]["active_patients"] == 1
    assert by_name["Shivamogga"]["active_patients"] == 1
    assert result["unmapped"]["active_patients"] == 1
    assert result["totals"] == {
        "active_patients": 7,
        "mapped_patients": 6,
        "unmapped_patients": 1,
        "districts_with_workload": 6,
    }
    assert by_name["Mysuru"]["conflict_types"] == [
        {"conflict_type": "blood_pressure_conflict", "label": "Blood Pressure", "count": 1},
        {"conflict_type": "haemoglobin_conflict", "label": "Haemoglobin Level", "count": 1},
    ]


def test_alias_normalization_and_empty_data():
    assert canonical_district("Mysore") == "Mysuru"
    assert canonical_district("Mysuru") == "Mysuru"
    assert canonical_district("Tumkur") == "Tumakuru"
    assert canonical_district("Tumakuru") == "Tumakuru"
    assert canonical_district("Belgaum") == "Belagavi"
    assert canonical_district("Gulbarga") == "Kalaburagi"
    assert canonical_district("Shimoga") == "Shivamogga"
    assert canonical_district("Mystery") == UNMAPPED
    assert canonical_district("") == UNMAPPED

    empty = aggregate_district_map(pd.DataFrame(), resolved_ids=[])
    assert empty["totals"]["active_patients"] == 0
    assert empty["unmapped"]["active_patients"] == 0
    assert len(empty["districts"]) == 30


def test_response_contains_no_patient_identifiers():
    result = aggregate_district_map(_synthetic_conflicts(), resolved_ids=[])
    serialized = json.dumps(result)
    assert "patient_id" not in serialized
    assert "P1" not in serialized
    assert "P8" not in serialized


def test_geojson_asset_has_license_and_canonical_names():
    assert GEOJSON_PATH.is_file()
    data = json.loads(GEOJSON_PATH.read_text(encoding="utf-8"))
    assert data["metadata"]["license"] == "CC BY 4.0"
    assert "DataMeet" in data["metadata"]["attribution"]
    assert len(data["features"]) == 30
    assert all(feature["properties"].get("CANONICAL") for feature in data["features"])


@pytest.fixture
def client(tmp_path, monkeypatch):
    shared_db = str(tmp_path / "auth.sqlite3")
    monkeypatch.setenv("AUTH_DATABASE_PATH", shared_db)
    monkeypatch.setenv("AUDIT_DATABASE_PATH", shared_db)
    monkeypatch.setenv("INTAKE_DATABASE_PATH", shared_db)
    monkeypatch.setenv("RELIABILITY_DATABASE_PATH", shared_db)
    monkeypatch.setenv("FOLLOW_UP_DATABASE_PATH", shared_db)
    monkeypatch.setenv("AUTH_BOOTSTRAP_EMAIL", ADMIN_EMAIL)
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(audit_store, "AUDIT_LOG", Path(tmp_path / "audit.csv"))
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client


def sign_in(client, email=ADMIN_EMAIL, password=ADMIN_PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def create_user(client, email, role, name):
    return client.post(
        "/auth/users",
        json={
            "email": email,
            "password": "StrongRolePass123!",
            "name": name,
            "role": role,
        },
    )


def test_endpoint_permissions_reviewed_exclusion_and_existing_breakdown(client):
    assert client.get("/conflicts/district-map").status_code == 401
    assert sign_in(client).status_code == 200

    before = client.get("/conflicts/district-map")
    assert before.status_code == 200, before.text
    payload = before.json()
    assert "districts" in payload
    assert "unmapped" in payload
    assert "totals" in payload
    assert "patient_id" not in before.text

    breakdown = client.get("/conflicts/breakdown")
    assert breakdown.status_code == 200
    assert set(breakdown.json()) == {
        "active_conflicts",
        "by_field_count",
        "by_district",
        "by_conflict_type",
    }

    patient = CONFLICTS[CONFLICTS["conflict_types"] != "no_conflict"].iloc[0]
    audit_store.append_resolution(
        {
            "patient_id": str(patient["patient_id"]),
            "name": str(patient.get("name") or ""),
            "district": str(patient.get("district") or ""),
            "conflict_types": str(patient.get("conflict_types") or ""),
            "resolution_method": "Bayesian Accepted",
            "resolved_by": ADMIN_EMAIL,
            "resolved_at": "2026-01-02T03:04:05+00:00",
            "reason": "",
            "manual_overrides": "{}",
        }
    )
    after = client.get("/conflicts/district-map").json()
    assert after["totals"]["active_patients"] == payload["totals"]["active_patients"] - 1

    assert create_user(client, "analyst@example.gov", "analyst", "Analyst").status_code == 201
    assert create_user(client, "chw@example.gov", "chw", "CHW").status_code == 201
    client.post("/auth/logout")
    assert sign_in(client, "analyst@example.gov", "StrongRolePass123!").status_code == 200
    assert client.get("/conflicts/district-map").status_code == 200
    client.post("/auth/logout")
    assert sign_in(client, "chw@example.gov", "StrongRolePass123!").status_code == 200
    assert client.get("/conflicts/district-map").status_code == 200
