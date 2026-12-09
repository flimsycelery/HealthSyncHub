import uuid
from datetime import date, datetime, timezone
from typing import Any

from api.routers.auth import get_user_record, list_user_records
from api.services import follow_up_store
from api.services.data_loader import CONFLICTS, FEATURES

DOMAINS = {"maternal", "child", "chronic"}
PRIORITIES = {"routine", "soon", "urgent"}
STATUSES = {"open", "in_progress", "completed", "cancelled"}
TERMINAL_STATUSES = {"completed", "cancelled"}
ALLOWED_TRANSITIONS = {
    ("open", "in_progress"),
    ("open", "cancelled"),
    ("in_progress", "completed"),
    ("in_progress", "cancelled"),
}
ASSIGNABLE_ROLES = ("admin", "clinician", "chw")


class FollowUpNotFound(Exception):
    pass


class FollowUpPermission(Exception):
    pass


class FollowUpConflict(Exception):
    pass


class FollowUpValidation(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _patient(patient_id: str) -> dict[str, Any]:
    text = str(patient_id or "").strip()
    if not text:
        raise FollowUpValidation("patient_id is required")
    rows = FEATURES[FEATURES["patient_id"].astype(str) == text]
    if rows.empty:
        raise FollowUpValidation("Patient not found in the loaded dataset")
    patient = rows.iloc[0].to_dict()
    name_rows = CONFLICTS[CONFLICTS["patient_id"].astype(str) == text]
    patient["patient_name"] = (
        str(name_rows.iloc[0]["name"])
        if not name_rows.empty and name_rows.iloc[0].get("name") is not None
        else text
    )
    return patient


def _assignee(email: str) -> dict[str, Any]:
    normalized = str(email or "").strip().lower()
    user = get_user_record(normalized)
    if user is None:
        raise FollowUpValidation("Assignee does not exist")
    if user["role"] not in ASSIGNABLE_ROLES:
        raise FollowUpValidation("Assignee must be an admin, clinician, or CHW")
    return user


def _validate_due_date(value: Any) -> str:
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except (TypeError, ValueError) as error:
        raise FollowUpValidation("due_date must be YYYY-MM-DD") from error


def _validate_priority(value: Any) -> str:
    priority = str(value or "").strip().lower()
    if priority not in PRIORITIES:
        raise FollowUpValidation(f"priority must be one of: {', '.join(sorted(PRIORITIES))}")
    return priority


def _validate_status(value: Any) -> str:
    status = str(value or "").strip().lower()
    if status not in STATUSES:
        raise FollowUpValidation(f"status must be one of: {', '.join(sorted(STATUSES))}")
    return status


def _validate_reason(value: Any) -> str:
    reason = str(value or "").strip()
    if len(reason) < 3 or len(reason) > 500:
        raise FollowUpValidation("reason must be 3-500 characters")
    return reason


def _validate_notes(value: Any) -> str:
    notes = str(value or "").strip()
    if len(notes) > 2000:
        raise FollowUpValidation("notes must be 2,000 characters or fewer")
    return notes


def _is_overdue(task: dict[str, Any]) -> bool:
    return (
        task.get("status") in {"open", "in_progress"}
        and str(task.get("due_date") or "") < date.today().isoformat()
    )


def _serialize(task: dict[str, Any], include_events: bool = False) -> dict[str, Any]:
    result = dict(task)
    result["overdue"] = _is_overdue(task)
    result["version"] = int(result.get("version") or 1)
    if include_events:
        result["events"] = follow_up_store.get_events(task["task_id"])
    return result


def _require_can_read(user: dict, task: dict) -> None:
    if user["role"] == "chw" and task["assigned_to"] != user["email"]:
        raise FollowUpPermission("You can only access tasks assigned to you")


def _require_can_write(user: dict, task: dict) -> None:
    if user["role"] == "analyst":
        raise FollowUpPermission("Analysts have read-only access")
    _require_can_read(user, task)


def list_tasks(user: dict, filters: dict[str, Any]) -> dict[str, Any]:
    status = str(filters.get("status") or "").strip().lower()
    if status and status not in STATUSES:
        raise FollowUpValidation("Unknown status filter")
    priority = str(filters.get("priority") or "").strip().lower()
    if priority and priority not in PRIORITIES:
        raise FollowUpValidation("Unknown priority filter")
    page = max(1, int(filters.get("page") or 1))
    limit = max(1, min(int(filters.get("limit") or 25), 100))
    scoped_email = user["email"] if user["role"] == "chw" else None
    assigned_to = str(filters.get("assigned_to") or "").strip().lower() or None
    if user["role"] == "chw":
        assigned_to = None
    records, total = follow_up_store.list_tasks(
        status=status or None,
        assigned_to=assigned_to,
        patient_id=str(filters.get("patient_id") or "").strip() or None,
        priority=priority or None,
        district=str(filters.get("district") or "").strip() or None,
        overdue=filters.get("overdue"),
        scoped_email=scoped_email,
        page=page,
        limit=limit,
    )
    return {
        "records": [_serialize(record) for record in records],
        "total": total,
        "page": page,
        "limit": limit,
    }


def summary(user: dict) -> dict[str, Any]:
    scoped_email = user["email"] if user["role"] == "chw" else None
    counts = follow_up_store.summary_counts(scoped_email)
    for status in STATUSES:
        counts.setdefault(status, 0)
    counts.setdefault("overdue", 0)
    counts.setdefault("due_this_week", 0)
    counts["total"] = sum(counts[status] for status in STATUSES)
    return counts


def get_task(user: dict, task_id: str) -> dict[str, Any]:
    task = follow_up_store.get_task(task_id)
    if task is None:
        raise FollowUpNotFound("Task not found")
    _require_can_read(user, task)
    return _serialize(task, include_events=True)


def create_task(user: dict, payload: dict[str, Any]) -> dict[str, Any]:
    if user["role"] not in {"admin", "clinician"}:
        raise FollowUpPermission("Only admins and clinicians can create tasks")

    patient = _patient(payload.get("patient_id"))
    patient_domain = str(patient.get("domain") or "").strip().lower()
    if patient_domain not in DOMAINS:
        patient_domain = ""
    domain = str(payload.get("domain") or patient_domain).strip().lower()
    if domain not in DOMAINS:
        raise FollowUpValidation("domain must be maternal, child, or chronic")
    if patient_domain and patient_domain != domain:
        raise FollowUpValidation("domain must match the patient's domain")

    assignee = _assignee(payload.get("assigned_to"))
    due_date = _validate_due_date(payload.get("due_date"))
    priority = _validate_priority(payload.get("priority"))
    reason = _validate_reason(payload.get("reason"))
    notes = _validate_notes(payload.get("notes"))

    now = _now()
    task = {
        "task_id": uuid.uuid4().hex,
        "patient_id": str(patient["patient_id"]),
        "domain": domain,
        "patient_name": patient.get("patient_name", ""),
        "district": str(patient.get("district") or ""),
        "village": str(patient.get("village") or ""),
        "assigned_to": assignee["email"],
        "due_date": due_date,
        "priority": priority,
        "reason": reason,
        "status": "open",
        "notes": notes,
        "created_by": user["email"],
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
        "version": 1,
    }
    event = {
        "task_id": task["task_id"],
        "actor_email": user["email"],
        "event_type": "created",
        "from_status": None,
        "to_status": "open",
        "notes": notes,
        "created_at": now,
    }
    created = follow_up_store.create_task(task, event)
    return _serialize(created, include_events=True)


def update_task(user: dict, task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    task = follow_up_store.get_task(task_id)
    if task is None:
        raise FollowUpNotFound("Task not found")
    _require_can_write(user, task)

    if task["status"] in TERMINAL_STATUSES:
        raise FollowUpValidation("Completed and cancelled tasks are terminal")

    provided = {key: value for key, value in payload.items() if value is not None}
    version = provided.pop("version", None)
    if version is None:
        raise FollowUpValidation("version is required")
    if int(version) != int(task["version"]):
        raise FollowUpConflict("Task was updated by someone else; reload and try again")

    allowed = {"status", "notes"}
    if user["role"] in {"admin", "clinician"}:
        allowed |= {"assigned_to", "due_date", "priority", "reason"}
    unexpected = set(provided) - allowed
    if unexpected:
        raise FollowUpPermission(
            f"Your role cannot change: {', '.join(sorted(unexpected))}"
        )

    updates: dict[str, Any] = {}
    old_status = task["status"]
    new_status = old_status
    if "status" in provided:
        new_status = _validate_status(provided["status"])
        if new_status != old_status:
            if (old_status, new_status) not in ALLOWED_TRANSITIONS:
                raise FollowUpValidation(
                    f"Status cannot change from {old_status} to {new_status}"
                )
            updates["status"] = new_status
            if new_status == "completed":
                updates["completed_at"] = _now()

    if "assigned_to" in provided:
        updates["assigned_to"] = _assignee(provided["assigned_to"])["email"]
    if "due_date" in provided:
        updates["due_date"] = _validate_due_date(provided["due_date"])
    if "priority" in provided:
        updates["priority"] = _validate_priority(provided["priority"])
    if "reason" in provided:
        updates["reason"] = _validate_reason(provided["reason"])
    if "notes" in provided:
        updates["notes"] = _validate_notes(provided["notes"])

    if not updates:
        return _serialize(task, include_events=True)

    if "status" in updates:
        event_type = "status_changed"
    elif "assigned_to" in updates:
        event_type = "assigned"
    else:
        event_type = "updated"
    event = {
        "task_id": task_id,
        "actor_email": user["email"],
        "event_type": event_type,
        "from_status": old_status,
        "to_status": new_status,
        "notes": updates.get("notes", ""),
        "created_at": _now(),
    }
    updated = follow_up_store.update_task(
        task_id=task_id,
        expected_version=int(task["version"]),
        updates=updates,
        event=event,
    )
    if updated is None:
        raise FollowUpConflict("Task was updated by someone else; reload and try again")
    return _serialize(updated, include_events=True)


def add_note(user: dict, task_id: str, note: str, version: int) -> dict[str, Any]:
    task = follow_up_store.get_task(task_id)
    if task is None:
        raise FollowUpNotFound("Task not found")
    _require_can_write(user, task)
    if task["status"] in TERMINAL_STATUSES:
        raise FollowUpValidation("Completed and cancelled tasks are terminal")
    if int(version) != int(task["version"]):
        raise FollowUpConflict("Task was updated by someone else; reload and try again")
    text = _validate_notes(note)
    if not text:
        raise FollowUpValidation("note is required")
    event = {
        "task_id": task_id,
        "actor_email": user["email"],
        "event_type": "note_added",
        "from_status": task["status"],
        "to_status": task["status"],
        "notes": text,
        "created_at": _now(),
    }
    updated, event_record = follow_up_store.append_note(
        task_id=task_id,
        expected_version=int(task["version"]),
        event=event,
    )
    if updated is None:
        raise FollowUpConflict("Task was updated by someone else; reload and try again")
    return {
        "task": _serialize(updated, include_events=True),
        "event": event_record,
    }


def patient_tasks(user: dict, patient_id: str) -> dict[str, Any]:
    _patient(patient_id)
    scoped_email = user["email"] if user["role"] == "chw" else None
    records, _ = follow_up_store.list_tasks(
        patient_id=str(patient_id),
        scoped_email=scoped_email,
        page=1,
        limit=200,
    )
    return {
        "patient_id": str(patient_id),
        "tasks": [_serialize(record) for record in records],
    }


def assignees() -> list[dict[str, Any]]:
    return list_user_records(ASSIGNABLE_ROLES)
