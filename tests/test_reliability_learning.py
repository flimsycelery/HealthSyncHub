import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.services import audit_store
from api.services.data_loader import CONFLICTS, RELIABILITY
from api.services.reliability_learning import compute_learning

ADMIN_EMAIL = "admin@example.gov"
ADMIN_PASSWORD = "StrongAdminPass123!"


def _features(domain="maternal"):
    return pd.DataFrame([{"patient_id": "P1", "domain": domain}])


def _reliability(domain="maternal"):
    return pd.DataFrame(
        [
            {
                "patient_id": "P1",
                "cadre": "ASHA",
                "domain": domain,
                "source_reliability": 0.70,
                "source_record_id": "S1",
                "haemoglobin_gdl": 11.0,
                "bcg_given": 1,
                "diastolic_bp": 80,
            },
            {
                "patient_id": "P1",
                "cadre": "PHC",
                "domain": domain,
                "source_reliability": 0.95,
                "source_record_id": "S2",
                "haemoglobin_gdl": 9.0,
                "bcg_given": 0,
                "diastolic_bp": 82,
            },
        ]
    )


def _audit(conflict_type, overrides, method="Manual Override"):
    return pd.DataFrame(
        [
            {
                "patient_id": "P1",
                "conflict_types": conflict_type,
                "resolution_method": method,
                "resolved_by": ADMIN_EMAIL,
                "resolved_at": "2026-01-02T03:04:05+00:00",
                "manual_overrides": json.dumps(overrides),
            }
        ]
    )


def test_manual_override_takes_precedence_over_resolved_value():
    resolved = {
        "maternal": pd.DataFrame([{"patient_id": "P1", "haemoglobin_gdl": 9.0}])
    }
    result = compute_learning(
        _audit("haemoglobin_conflict", {"haemoglobin": 11.0}),
        _features(),
        _reliability(),
        resolved,
    )
    rows = {row["cadre"]: row for row in result["rows"]}
    assert rows["ASHA"]["successes"] == 1
    assert rows["ASHA"]["failures"] == 0
    assert rows["PHC"]["successes"] == 0
    assert rows["PHC"]["failures"] == 1
    assert result["evidence_count"] == 2


def test_accepted_proposal_uses_confirmed_resolved_value():
    resolved = {
        "maternal": pd.DataFrame([{"patient_id": "P1", "haemoglobin_gdl": 9.0}])
    }
    result = compute_learning(
        _audit("haemoglobin_conflict", {}, method="Bayesian Accepted"),
        _features(),
        _reliability(),
        resolved,
    )
    rows = {row["cadre"]: row for row in result["rows"]}
    assert rows["ASHA"]["successes"] == 0
    assert rows["ASHA"]["failures"] == 1
    assert rows["PHC"]["successes"] == 1
    assert rows["PHC"]["failures"] == 0


def test_sparse_evidence_is_shrunk_and_marked_insufficient():
    resolved = {
        "maternal": pd.DataFrame([{"patient_id": "P1", "haemoglobin_gdl": 11.0}])
    }
    result = compute_learning(
        _audit("haemoglobin_conflict", {"haemoglobin": 11.0}),
        _features(),
        _reliability(),
        resolved,
        min_evidence=5,
    )
    row = next(item for item in result["rows"] if item["cadre"] == "ASHA")
    assert row["evidence_count"] == 1
    assert row["supported"] is False
    assert row["confidence"] == "insufficient"
    assert row["prior_weight"] < row["learned_weight"] < 1.0
    assert result["supported_rows"] == 0


def test_categorical_values_are_matched_exactly_after_normalisation():
    reliability = _reliability("child")
    resolved = {
        "child": pd.DataFrame([{"patient_id": "P1", "bcg_given": 1}])
    }
    result = compute_learning(
        _audit("immunization_conflict_bcg_given", {}),
        _features("child"),
        reliability,
        resolved,
    )
    rows = {row["cadre"]: row for row in result["rows"]}
    assert rows["ASHA"]["successes"] == 1
    assert rows["PHC"]["failures"] == 1


def test_fields_without_safe_comparison_are_skipped():
    resolved = {
        "maternal": pd.DataFrame([{"patient_id": "P1", "diastolic_bp": 80}])
    }
    result = compute_learning(
        _audit("bp_diastolic_conflict", {"bp_diastolic": 80}),
        _features(),
        _reliability(),
        resolved,
    )
    assert result["evidence_count"] == 0
    assert result["skipped_fields"] >= 1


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


def test_reliability_learning_endpoints_roles_versions_and_regressions(client):
    assert sign_in(client).status_code == 200
    baseline_reliability = client.get("/reliability/").json()
    assert isinstance(baseline_reliability, list)

    empty = client.get("/reliability/learning").json()
    assert empty["version"] is None

    first = client.post("/reliability/learning/recompute", json={"note": "first"})
    assert first.status_code == 200, first.text
    first_data = first.json()
    assert first_data["version_id"] >= 1
    assert first_data["evidence_count"] == 0
    assert first_data["supported_rows"] == 0
    assert first_data["rows"]

    second = client.post("/reliability/learning/recompute", json={"note": "second"})
    assert second.status_code == 200, second.text
    assert second.json()["version_id"] > first_data["version_id"]

    history = client.get("/reliability/learning/history").json()["versions"]
    assert len(history) == 2
    assert history[0]["version_id"] == second.json()["version_id"]

    assert client.get("/reliability/").json() == baseline_reliability

    assert create_user(client, "clinician@example.gov", "clinician", "Clinician").status_code == 201
    assert create_user(client, "analyst@example.gov", "analyst", "Analyst").status_code == 201
    client.post("/auth/logout")

    assert sign_in(client, "clinician@example.gov", "StrongRolePass123!").status_code == 200
    assert client.get("/reliability/learning").status_code == 200
    assert client.post("/reliability/learning/recompute", json={}).status_code == 403
    client.post("/auth/logout")

    assert sign_in(client, "analyst@example.gov", "StrongRolePass123!").status_code == 200
    assert client.get("/reliability/learning").status_code == 200
    assert client.get("/reliability/learning/history").status_code == 200
    assert client.post("/reliability/learning/recompute", json={}).status_code == 403

    assert client.get("/patients/summary").status_code == 200
    notifications = client.get("/patients/notifications").json()
    assert "outstanding_conflicts" in notifications
    assert client.get("/intake/uploads").status_code == 200


def test_recompute_uses_recorded_human_decisions(client):
    assert sign_in(client).status_code == 200
    conflict = CONFLICTS[
        CONFLICTS["conflict_types"].astype(str).str.contains("haemoglobin_conflict", regex=False)
    ].iloc[0]
    patient_id = str(conflict["patient_id"])
    sources = RELIABILITY[RELIABILITY["patient_id"].astype(str) == patient_id]
    value_row = sources[sources["haemoglobin_gdl"].notna()].iloc[0]
    override_value = float(value_row["haemoglobin_gdl"])
    audit_store.append_resolution(
        {
            "patient_id": patient_id,
            "name": str(conflict.get("name") or ""),
            "district": str(conflict.get("district") or ""),
            "conflict_types": "haemoglobin_conflict",
            "resolution_method": "Manual Override",
            "resolved_by": ADMIN_EMAIL,
            "resolved_at": datetime.now(timezone.utc).isoformat(),
            "reason": "Synthetic reliability learning test.",
            "manual_overrides": json.dumps({"haemoglobin": override_value}),
        }
    )
    response = client.post("/reliability/learning/recompute", json={"note": "evidence"})
    assert response.status_code == 200, response.text
    assert response.json()["evidence_count"] >= 1
