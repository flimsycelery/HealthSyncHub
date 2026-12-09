from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from api.routers.auth import require_roles
from api.services import intake_service

router = APIRouter(
    prefix="/intake",
    tags=["Intake"],
    dependencies=[Depends(require_roles("admin", "clinician", "analyst"))],
)


class ProcessRequest(BaseModel):
    mapping: dict[str, str] = Field(default_factory=dict)
    default_domain: Optional[str] = None


@router.get("/fields")
def intake_fields():
    return {"fields": intake_service.field_definitions()}


@router.get("/uploads")
def list_uploads():
    uploads = intake_service.intake_store.list_uploads()
    return {"uploads": [intake_service.public_upload(item) for item in uploads]}


@router.post("/uploads", status_code=201)
def create_upload(
    file: UploadFile = File(...),
    user: dict = Depends(require_roles("admin", "clinician")),
):
    try:
        return intake_service.create_upload(
            content=file.file.read(),
            filename=file.filename or "upload.csv",
            created_by=user["email"],
        )
    except intake_service.IntakeValidationError as error:
        raise HTTPException(status_code=422, detail=error.report) from error


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: str):
    upload = intake_service.intake_store.get_upload(upload_id)
    if upload is None:
        raise HTTPException(status_code=404, detail="Upload not found")
    return intake_service.public_upload(upload)


@router.post("/uploads/{upload_id}/process", status_code=202)
def process_upload(
    upload_id: str,
    payload: ProcessRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_roles("admin", "clinician")),
):
    try:
        upload = intake_service.prepare_processing(
            upload_id=upload_id,
            mapping=payload.mapping,
            default_domain=payload.default_domain,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Upload not found") from error
    except intake_service.IntakeStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except intake_service.IntakeValidationError as error:
        raise HTTPException(status_code=422, detail=error.report) from error

    background_tasks.add_task(intake_service.run_pipeline, upload_id)
    return upload


@router.get("/uploads/{upload_id}/artifacts/{artifact_name}")
def get_artifact(upload_id: str, artifact_name: str):
    path = intake_service.get_artifact_path(upload_id, artifact_name)
    if path is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(
        path,
        media_type="text/csv",
        filename=f"{upload_id}-{artifact_name}",
    )
