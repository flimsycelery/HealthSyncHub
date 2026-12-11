from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable

import pandas as pd

from api.services.district_reference import (
    REFERENCE_DISTRICTS,
    UNMAPPED,
    canonical_district,
)

CONFLICT_LABELS = {
    "haemoglobin_conflict": "Haemoglobin Level",
    "blood_pressure_conflict": "Blood Pressure",
    "blood_sugar_conflict": "Blood Sugar (Fasting)",
    "anc_visit_conflict": "ANC Visits",
    "weight_conflict": "Body Weight",
    "fundal_height_conflict": "Fundal Height",
    "bp_diastolic_conflict": "Diastolic Blood Pressure",
    "bp_systolic_conflict": "Systolic Blood Pressure",
    "child_height_conflict": "Child Height",
    "child_weight_conflict": "Child Weight",
    "creatinine_conflict": "Creatinine",
    "fasting_glucose_conflict": "Fasting Glucose",
    "haz_conflict": "Height-for-Age Score",
    "hba1c_conflict": "HbA1c",
    "missed_doses_conflict": "Missed Doses",
    "muac_conflict": "MUAC",
    "postprandial_glucose_conflict": "Postprandial Glucose",
    "waz_conflict": "Weight-for-Age Score",
}


def conflict_label(conflict_type: str) -> str:
    if conflict_type in CONFLICT_LABELS:
        return CONFLICT_LABELS[conflict_type]
    if conflict_type.startswith("immunization_conflict_"):
        field = conflict_type.removeprefix("immunization_conflict_").removesuffix("_given")
        return f"{field.replace('_', ' ').title()} Recorded"
    return conflict_type.replace("_conflict", "").replace("_", " ").title()


def _active_frame(conflicts: pd.DataFrame, resolved_ids: Iterable[str]) -> pd.DataFrame:
    if conflicts is None or conflicts.empty:
        return pd.DataFrame(columns=["patient_id", "district", "conflict_types"])
    resolved = {str(value) for value in (resolved_ids or [])}
    active = conflicts[
        (conflicts["conflict_types"].astype(str) != "no_conflict")
        & (~conflicts["patient_id"].astype(str).isin(resolved))
    ]
    return active.drop_duplicates("patient_id")


def _type_counts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        seen = set()
        for conflict_type in str(row.get("conflict_types") or "").split(","):
            conflict_type = conflict_type.strip()
            if not conflict_type or conflict_type == "no_conflict" or conflict_type in seen:
                continue
            seen.add(conflict_type)
            counts[conflict_type] += 1
    return [
        {
            "conflict_type": conflict_type,
            "label": conflict_label(conflict_type),
            "count": int(count),
        }
        for conflict_type, count in sorted(
            counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]


def aggregate_district_map(
    conflicts: pd.DataFrame,
    resolved_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Return aggregate unresolved workload by canonical district.

    Only distinct unresolved patients are counted. No patient identifiers,
    names, or source records are returned.
    """
    active = _active_frame(conflicts, resolved_ids or [])
    district_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in active.to_dict(orient="records"):
        district = canonical_district(row.get("district"))
        district_rows[district].append(row)

    districts = []
    for name in REFERENCE_DISTRICTS:
        rows = district_rows.get(name, [])
        raw_labels = sorted(
            {
                str(row.get("district"))
                for row in rows
                if str(row.get("district") or "").strip()
            }
        )
        districts.append(
            {
                "district": name,
                "filter_value": raw_labels[0] if raw_labels else name,
                "active_patients": int(len(rows)),
                "conflict_types": _type_counts(rows),
                "mapped": True,
            }
        )

    unmapped_rows = district_rows.get(UNMAPPED, [])
    unmapped = {
        "district": UNMAPPED,
        "filter_value": UNMAPPED,
        "active_patients": int(len(unmapped_rows)),
        "conflict_types": _type_counts(unmapped_rows),
        "mapped": False,
    }
    mapped_patients = sum(item["active_patients"] for item in districts)
    active_patients = mapped_patients + unmapped["active_patients"]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "districts": districts,
        "unmapped": unmapped,
        "totals": {
            "active_patients": int(active_patients),
            "mapped_patients": int(mapped_patients),
            "unmapped_patients": int(unmapped["active_patients"]),
            "districts_with_workload": int(
                sum(1 for item in districts if item["active_patients"] > 0)
            ),
        },
        "source": "Current unresolved conflict workload from the loaded dataset.",
        "note": (
            "Counts are review workload, not disease incidence, prevalence, "
            "or clinical risk. Reviewed patients are excluded."
        ),
    }
