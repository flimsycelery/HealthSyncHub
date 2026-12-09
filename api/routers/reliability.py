from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from api.services import reliability_learning, reliability_store
from api.services.data_loader import (
    RELIABILITY
)
from api.routers.auth import require_roles

router = APIRouter(
    prefix="/reliability",
    tags=["Reliability"],
    dependencies=[Depends(require_roles("admin", "clinician", "analyst"))],
)


class RecomputeRequest(BaseModel):
    note: str = Field(default="", max_length=500)


@router.get("/")
def reliability_scores():
    result = RELIABILITY.groupby("cadre").agg(
        source_reliability=("source_reliability", "mean"),
        records=("source_reliability", "count"),
    ).reset_index()
    return result.to_dict(orient="records")


@router.get("/learning")
def learned_reliability():
    version = reliability_store.get_latest_version()
    if version is None:
        return {
            "version": None,
            "rows": [],
            "message": "No reliability recomputation has been run yet.",
        }
    return version


@router.get("/learning/history")
def learned_reliability_history(limit: int = Query(20, ge=1, le=100)):
    return {"versions": reliability_store.list_versions(limit=limit)}


@router.post("/learning/recompute")
def recompute_learned_reliability(
    payload: RecomputeRequest | None = None,
    user: dict = Depends(require_roles("admin")),
):
    note = payload.note if payload is not None else ""
    return reliability_learning.recompute(user["email"], note=note)