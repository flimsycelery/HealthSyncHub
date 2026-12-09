from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.routers.auth import require_roles
from api.services import follow_up_service

router = APIRouter(
    prefix="/follow-ups",
    tags=["Follow-ups"],
    dependencies=[Depends(require_roles("admin", "clinician", "analyst", "chw"))],
)


class CreateTaskRequest(BaseModel):
    patient_id: str
    domain: Optional[str] = None
    assigned_to: str
    due_date: str
    priority: str = "routine"
    reason: str = Field(min_length=3, max_length=500)
    notes: str = Field(default="", max_length=2000)


class UpdateTaskRequest(BaseModel):
    version: int = Field(ge=1)
    status: Optional[str] = None
    assigned_to: Optional[str] = None
    due_date: Optional[str] = None
    priority: Optional[str] = None
    reason: Optional[str] = None
    notes: Optional[str] = None


class NoteRequest(BaseModel):
    version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=2000)


def _raise_http(error: Exception):
    if isinstance(error, follow_up_service.FollowUpNotFound):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, follow_up_service.FollowUpPermission):
        return HTTPException(status_code=403, detail=str(error))
    if isinstance(error, follow_up_service.FollowUpConflict):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


@router.get("/summary")
def follow_up_summary(
    user: dict = Depends(require_roles("admin", "clinician", "analyst", "chw")),
):
    return follow_up_service.summary(user)


@router.get("/assignees")
def follow_up_assignees(
    user: dict = Depends(require_roles("admin", "clinician")),
):
    return {"assignees": follow_up_service.assignees()}


@router.get("/")
def list_follow_ups(
    status: Optional[str] = None,
    assigned_to: Optional[str] = None,
    patient_id: Optional[str] = None,
    priority: Optional[str] = None,
    district: Optional[str] = None,
    overdue: Optional[bool] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    user: dict = Depends(require_roles("admin", "clinician", "analyst", "chw")),
):
    try:
        return follow_up_service.list_tasks(
            user,
            {
                "status": status,
                "assigned_to": assigned_to,
                "patient_id": patient_id,
                "priority": priority,
                "district": district,
                "overdue": overdue,
                "page": page,
                "limit": limit,
            },
        )
    except follow_up_service.FollowUpValidation as error:
        raise _raise_http(error) from error


@router.post("/", status_code=201)
def create_follow_up(
    payload: CreateTaskRequest,
    user: dict = Depends(require_roles("admin", "clinician")),
):
    try:
        return follow_up_service.create_task(user, payload.model_dump())
    except (
        follow_up_service.FollowUpValidation,
        follow_up_service.FollowUpPermission,
        follow_up_service.FollowUpNotFound,
    ) as error:
        raise _raise_http(error) from error


@router.get("/{task_id}")
def get_follow_up(
    task_id: str,
    user: dict = Depends(require_roles("admin", "clinician", "analyst", "chw")),
):
    try:
        return follow_up_service.get_task(user, task_id)
    except (
        follow_up_service.FollowUpNotFound,
        follow_up_service.FollowUpPermission,
    ) as error:
        raise _raise_http(error) from error


@router.patch("/{task_id}")
def update_follow_up(
    task_id: str,
    payload: UpdateTaskRequest,
    user: dict = Depends(require_roles("admin", "clinician", "chw")),
):
    try:
        return follow_up_service.update_task(
            user, task_id, payload.model_dump(exclude_unset=True)
        )
    except (
        follow_up_service.FollowUpValidation,
        follow_up_service.FollowUpPermission,
        follow_up_service.FollowUpConflict,
        follow_up_service.FollowUpNotFound,
    ) as error:
        raise _raise_http(error) from error


@router.post("/{task_id}/notes")
def add_follow_up_note(
    task_id: str,
    payload: NoteRequest,
    user: dict = Depends(require_roles("admin", "clinician", "chw")),
):
    try:
        return follow_up_service.add_note(user, task_id, payload.note, payload.version)
    except (
        follow_up_service.FollowUpValidation,
        follow_up_service.FollowUpPermission,
        follow_up_service.FollowUpConflict,
        follow_up_service.FollowUpNotFound,
    ) as error:
        raise _raise_http(error) from error
