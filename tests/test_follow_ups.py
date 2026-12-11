from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.services import audit_store
from api.services.data_loader import FEATURES

ADMIN_EMAIL = "admin@example.gov"
ADMIN_PASSWORD = "StrongAdminPass123!"
PATIENT_ID = str(FEATURES.iloc[0]["patient_id"])
PATIENT_DOMAIN = str(FEATURES.iloc[0]["domain"])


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


def make_task(client, assigned_to="clinician@example.gov", due=None, priority="routine", reason="Synthetic follow-up"):
    return client.post(
        "/follow-ups/",
        json={
            "patient_id": PATIENT_ID,
            "domain": PATIENT_DOMAIN,
            "assigned_to": assigned_to,
            "due_date": due or (date.today() + timedelta(days=2)).isoformat(),
            "priority": priority,
            "reason": reason,
            "notes": "Created by test",
        },
    )


def test_create_list_summary_overdue_patient_endpoint_and_event_history(client):
    assert sign_in(client).status_code == 200
    assert create_user(client, "clinician@example.gov", "clinician", "Clinician").status_code == 201

    created = make_task(client, due=(date.today() - timedelta(days=1)).isoformat(), priority="urgent")
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "open"
    assert task["version"] == 1
    assert task["overdue"] is True
    assert task["domain"] == PATIENT_DOMAIN
    assert task["events"][0]["event_type"] == "created"
    assert task["events"][0]["actor_email"] == ADMIN_EMAIL

    listing = client.get("/follow-ups/").json()
    assert listing["total"] == 1
    assert listing["records"][0]["task_id"] == task["task_id"]

    summary = client.get("/follow-ups/summary").json()
    assert summary["open"] == 1
    assert summary["overdue"] == 1

    patient_tasks = client.get(f"/patients/{PATIENT_ID}/follow-ups").json()
    assert patient_tasks["tasks"][0]["task_id"] == task["task_id"]

    detail = client.get(f"/follow-ups/{task['task_id']}").json()
    assert len(detail["events"]) == 1

    filtered = client.get("/follow-ups/", params={"overdue": "true"}).json()
    assert filtered["total"] == 1


def test_status_flow_version_conflicts_terminal_and_notes(client):
    assert sign_in(client).status_code == 200
    assert create_user(client, "clinician@example.gov", "clinician", "Clinician").status_code == 201
    task = make_task(client).json()

    started = client.patch(
        f"/follow-ups/{task['task_id']}",
        json={"version": 1, "status": "in_progress"},
    )
    assert started.status_code == 200, started.text
    assert started.json()["version"] == 2
    assert started.json()["status"] == "in_progress"

    stale = client.patch(
        f"/follow-ups/{task['task_id']}",
        json={"version": 1, "status": "completed"},
    )
    assert stale.status_code == 409, stale.text

    completed = client.patch(
        f"/follow-ups/{task['task_id']}",
        json={"version": 2, "status": "completed"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["version"] == 3
    assert completed.json()["completed_at"]

    event_types = [event["event_type"] for event in completed.json()["events"]]
    assert event_types == ["created", "status_changed", "status_changed"]

    reopen = client.patch(
        f"/follow-ups/{task['task_id']}",
        json={"version": 3, "status": "open"},
    )
    assert reopen.status_code == 422

    note_after_terminal = client.post(
        f"/follow-ups/{task['task_id']}/notes",
        json={"version": 3, "note": "Too late"},
    )
    assert note_after_terminal.status_code == 422

    second = make_task(client, reason="Direct completion test").json()
    invalid = client.patch(
        f"/follow-ups/{second['task_id']}",
        json={"version": 1, "status": "completed"},
    )
    assert invalid.status_code == 422

    third = make_task(client, reason="Note test").json()
    noted = client.post(
        f"/follow-ups/{third['task_id']}/notes",
        json={"version": 1, "note": "Called the patient."},
    )
    assert noted.status_code == 200, noted.text
    assert noted.json()["task"]["version"] == 2
    assert noted.json()["event"]["event_type"] == "note_added"


def test_role_access_assignment_and_chw_scoping(client):
    assert sign_in(client).status_code == 200
    assert create_user(client, "clinician@example.gov", "clinician", "Clinician").status_code == 201
    assert create_user(client, "chw@example.gov", "chw", "CHW").status_code == 201
    assert create_user(client, "analyst@example.gov", "analyst", "Analyst").status_code == 201

    chw_task = make_task(client, assigned_to="chw@example.gov").json()
    other_task = make_task(client, assigned_to="clinician@example.gov", reason="Clinician task").json()

    assert client.post(
        "/follow-ups/",
        json={
            "patient_id": PATIENT_ID,
            "assigned_to": "missing@example.gov",
            "due_date": date.today().isoformat(),
            "priority": "routine",
            "reason": "Missing assignee",
        },
    ).status_code == 422
    assert client.post(
        "/follow-ups/",
        json={
            "patient_id": PATIENT_ID,
            "assigned_to": "analyst@example.gov",
            "due_date": date.today().isoformat(),
            "priority": "routine",
            "reason": "Analyst cannot be assigned",
        },
    ).status_code == 422
    assert client.post(
        "/follow-ups/",
        json={
            "patient_id": "NOT-A-PATIENT",
            "assigned_to": "chw@example.gov",
            "due_date": date.today().isoformat(),
            "priority": "routine",
            "reason": "Missing patient",
        },
    ).status_code == 422

    client.post("/auth/logout")
    assert sign_in(client, "chw@example.gov", "StrongRolePass123!").status_code == 200
    own = client.get("/follow-ups/").json()
    assert own["total"] == 1
    assert own["records"][0]["task_id"] == chw_task["task_id"]
    assert client.get(f"/follow-ups/{other_task['task_id']}").status_code == 403
    assert client.patch(
        f"/follow-ups/{other_task['task_id']}",
        json={"version": 1, "status": "in_progress"},
    ).status_code == 403
    assert client.post(
        "/follow-ups/",
        json={
            "patient_id": PATIENT_ID,
            "assigned_to": "chw@example.gov",
            "due_date": date.today().isoformat(),
            "priority": "routine",
            "reason": "CHW cannot create",
        },
    ).status_code == 403

    own_update = client.patch(
        f"/follow-ups/{chw_task['task_id']}",
        json={"version": 1, "status": "in_progress"},
    )
    assert own_update.status_code == 200, own_update.text
    assert own_update.json()["events"][-1]["actor_email"] == "chw@example.gov"

    reassign = client.patch(
        f"/follow-ups/{chw_task['task_id']}",
        json={"version": 2, "assigned_to": "clinician@example.gov"},
    )
    assert reassign.status_code == 403

    patient_tasks = client.get(f"/patients/{PATIENT_ID}/follow-ups").json()
    assert [item["task_id"] for item in patient_tasks["tasks"]] == [chw_task["task_id"]]

    client.post("/auth/logout")
    assert sign_in(client, "analyst@example.gov", "StrongRolePass123!").status_code == 200
    assert client.get("/follow-ups/").status_code == 200
    assert client.get(f"/follow-ups/{chw_task['task_id']}").status_code == 200
    assert client.patch(
        f"/follow-ups/{chw_task['task_id']}",
        json={"version": 2, "status": "completed"},
    ).status_code == 403
    assert client.post(
        f"/follow-ups/{chw_task['task_id']}/notes",
        json={"version": 2, "note": "Analyst note"},
    ).status_code == 403


def test_clinician_can_create_and_assign(client):
    assert sign_in(client).status_code == 200
    assert create_user(client, "clinician@example.gov", "clinician", "Clinician").status_code == 201
    assert create_user(client, "chw@example.gov", "chw", "CHW").status_code == 201
    client.post("/auth/logout")

    assert sign_in(client, "clinician@example.gov", "StrongRolePass123!").status_code == 200
    created = make_task(client, assigned_to="chw@example.gov")
    assert created.status_code == 201, created.text
    assignees = client.get("/follow-ups/assignees").json()["assignees"]
    assert {item["email"] for item in assignees} >= {"clinician@example.gov", "chw@example.gov", ADMIN_EMAIL}


def test_admin_can_create_task_with_exact_frontend_payload(client):
    assert sign_in(client).status_code == 200
    response = client.post(
        "/follow-ups/",
        json={
            "patient_id": PATIENT_ID,
            "domain": None,
            "assigned_to": ADMIN_EMAIL,
            "due_date": (date.today() + timedelta(days=1)).isoformat(),
            "priority": "routine",
            "reason": "Synthetic frontend payload",
            "notes": "",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["assigned_to"] == ADMIN_EMAIL
    assert response.json()["status"] == "open"

    missing_assignee = client.post(
        "/follow-ups/",
        json={
            "patient_id": PATIENT_ID,
            "domain": None,
            "due_date": date.today().isoformat(),
            "priority": "routine",
            "reason": "Missing assignee field",
            "notes": "",
        },
    )
    assert missing_assignee.status_code == 422


def test_existing_reliability_patient_notification_and_intake_shapes(client):
    assert sign_in(client).status_code == 200
    assert isinstance(client.get("/reliability/").json(), list)

    summary = client.get("/patients/summary").json()
    assert "total_patients" in summary
    notifications = client.get("/patients/notifications").json()
    assert "outstanding_conflicts" in notifications

    detail = client.get(f"/patients/{PATIENT_ID}").json()
    assert "resolved_values" in detail
    assert "timeline" in detail

    intake = client.get("/intake/uploads").json()
    assert "uploads" in intake
