import csv
import io
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from rapidfuzz import fuzz, process as fuzz_process

from api.services import intake_store
from src.ingestion.standardizer import ALL_NUMERIC, BOOL_FIELDS

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20_000
DOMAINS = ("maternal", "child", "chronic")
REQUIRED_FIELDS = ("patient_id", "name", "district", "village", "cadre")
NUMERIC_FIELDS = set(ALL_NUMERIC) | set(BOOL_FIELDS)


def _field(key, label, group, *, required=False, aliases=()):
    return {
        "key": key,
        "label": label,
        "group": group,
        "required": required,
        "aliases": tuple(aliases),
    }


FIELD_DEFINITIONS = [
    _field("patient_id", "Patient ID", "Identity", required=True, aliases=("patient id", "patientid", "id")),
    _field("name", "Patient name", "Identity", required=True, aliases=("full name", "patient name")),
    _field("age", "Age", "Identity", aliases=("age years",)),
    _field("gender", "Gender", "Identity", aliases=("sex",)),
    _field("dob", "Date of birth", "Identity", aliases=("date of birth", "birth date", "birthdate")),
    _field("district", "District", "Location", required=True),
    _field("village", "Village", "Location", required=True),
    _field("taluk", "Taluk / block", "Location", aliases=("taluk", "block")),
    _field("cadre", "Source cadre", "Source", required=True, aliases=("source", "worker type", "source type", "cadre type")),
    _field("domain", "Patient domain", "Source", aliases=("patient type", "category", "health domain")),
    _field("visit_date", "Visit date", "Source", aliases=("visit date", "date of visit")),
    _field("record_entry_date", "Record entry date", "Source", aliases=("entry date", "record date")),
    _field("source_record_id", "Source record ID", "Source", aliases=("record id", "source id", "source record")),
    # Maternal
    _field("haemoglobin_gdl", "Haemoglobin (g/dL)", "Maternal", aliases=("haemoglobin", "hemoglobin", "hb")),
    _field("systolic_bp", "Systolic blood pressure", "Maternal", aliases=("systolic", "sbp", "bp systolic")),
    _field("diastolic_bp", "Diastolic blood pressure", "Maternal", aliases=("diastolic", "dbp", "bp diastolic")),
    _field("blood_sugar_fasting", "Fasting blood sugar", "Maternal", aliases=("fasting blood sugar", "fbs", "blood sugar")),
    _field("weight_kg", "Weight (kg)", "Maternal", aliases=("weight",)),
    _field("fundal_height_cm", "Fundal height (cm)", "Maternal", aliases=("fundal height",)),
    _field("anc_visits_count", "ANC visits", "Maternal", aliases=("anc visits", "anc count")),
    _field("gravida", "Gravida", "Maternal"),
    _field("parity", "Parity", "Maternal"),
    _field("gestational_age_weeks", "Gestational age (weeks)", "Maternal", aliases=("gestational age",)),
    _field("lmp_date", "LMP date", "Maternal", aliases=("lmp", "last menstrual period")),
    _field("edd", "Expected delivery date", "Maternal", aliases=("expected delivery date",)),
    _field("tt_1_given", "TT 1 given", "Maternal"),
    _field("tt_2_given", "TT 2 given", "Maternal"),
    _field("ifa_tablets_given", "IFA tablets given", "Maternal", aliases=("ifa tablets",)),
    _field("urine_albumin", "Urine albumin", "Maternal"),
    _field("oedema_present", "Oedema present", "Maternal", aliases=("edema present",)),
    _field("pallor_present", "Pallor present", "Maternal"),
    # Child
    _field("child_age_months", "Child age (months)", "Child", aliases=("child age", "age months")),
    _field("weight_child_kg", "Child weight (kg)", "Child", aliases=("child weight",)),
    _field("height_cm", "Height (cm)", "Child", aliases=("height",)),
    _field("muac_cm", "MUAC (cm)", "Child", aliases=("muac",)),
    _field("waz_score", "Weight-for-age z-score", "Child", aliases=("waz",)),
    _field("haz_score", "Height-for-age z-score", "Child", aliases=("haz",)),
    _field("sam_status", "SAM status", "Child", aliases=("sam",)),
    _field("haemoglobin_child", "Child haemoglobin", "Child", aliases=("child haemoglobin", "child hemoglobin")),
    _field("bcg_given", "BCG given", "Child"),
    _field("opv0_given", "OPV 0 given", "Child"),
    _field("opv1_given", "OPV 1 given", "Child"),
    _field("opv2_given", "OPV 2 given", "Child"),
    _field("opv3_given", "OPV 3 given", "Child"),
    _field("dpt1_given", "DPT 1 given", "Child"),
    _field("dpt2_given", "DPT 2 given", "Child"),
    _field("dpt3_given", "DPT 3 given", "Child"),
    _field("hepatitis_b_given", "Hepatitis B given", "Child"),
    _field("measles_given", "Measles given", "Child"),
    _field("mmr_given", "MMR given", "Child"),
    _field("pentavalent_given", "Pentavalent given", "Child"),
    _field("vitamin_a_given", "Vitamin A given", "Child"),
    _field("ifa_child_given", "Child IFA given", "Child"),
    _field("deworming_given", "Deworming given", "Child"),
    _field("developmental_milestone_met", "Developmental milestone met", "Child", aliases=("developmental milestone",)),
    # Chronic
    _field("chronic_condition", "Chronic condition", "Chronic", aliases=("condition",)),
    _field("fasting_blood_sugar", "Fasting blood sugar (chronic)", "Chronic", aliases=("fasting glucose", "fbs chronic")),
    _field("postprandial_blood_sugar", "Postprandial blood sugar", "Chronic", aliases=("postprandial glucose", "ppbs")),
    _field("hba1c", "HbA1c", "Chronic", aliases=("hb a1c", "a1c")),
    _field("random_blood_glucose", "Random blood glucose", "Chronic"),
    _field("bmi", "BMI", "Chronic"),
    _field("waist_circumference", "Waist circumference", "Chronic"),
    _field("bp_systolic_reading1", "Systolic BP reading 1", "Chronic"),
    _field("bp_systolic_reading2", "Systolic BP reading 2", "Chronic"),
    _field("bp_diastolic_reading1", "Diastolic BP reading 1", "Chronic"),
    _field("bp_diastolic_reading2", "Diastolic BP reading 2", "Chronic"),
    _field("pulse_rate", "Pulse rate", "Chronic"),
    _field("creatinine", "Creatinine", "Chronic"),
    _field("urine_microalbumin", "Urine microalbumin", "Chronic"),
    _field("missed_doses_count", "Missed doses", "Chronic", aliases=("missed doses",)),
    _field("tb_weight_kg", "TB weight (kg)", "Chronic"),
    _field("treatment_category", "TB treatment category", "Chronic"),
    _field("treatment_phase", "TB treatment phase", "Chronic"),
    _field("dots_provider", "DOTS provider", "Chronic"),
    _field("hiv_coinfection", "HIV coinfection", "Chronic"),
    _field("side_effects_reported", "Side effects reported", "Chronic"),
    _field("contact_tracing_done", "Contact tracing done", "Chronic"),
    _field("sputum_smear_result", "Sputum smear result", "Chronic"),
    _field("genexpert_result", "GeneXpert result", "Chronic"),
    _field("chest_xray_result", "Chest X-ray result", "Chronic"),
    _field("medication_name", "Medication name", "Chronic"),
    _field("insulin_dependent", "Insulin dependent", "Chronic"),
    _field("diabetes_medication_adherence", "Diabetes medication adherence", "Chronic"),
    _field("hypertension_medication_adherence", "Hypertension medication adherence", "Chronic"),
    _field("salt_intake_compliant", "Salt intake compliant", "Chronic"),
    _field("physical_activity_compliant", "Physical activity compliant", "Chronic"),
    _field("foot_examination_done", "Foot examination done", "Chronic"),
    _field("eye_examination_done", "Eye examination done", "Chronic"),
    _field("fundoscopy_done", "Fundoscopy done", "Chronic"),
    _field("ecg_done", "ECG done", "Chronic"),
    _field("potassium", "Potassium", "Chronic"),
]

FIELD_BY_KEY = {field["key"]: field for field in FIELD_DEFINITIONS}

CHILD_FIELDS = {field["key"] for field in FIELD_DEFINITIONS if field["group"] == "Child"}
CHRONIC_FIELDS = {field["key"] for field in FIELD_DEFINITIONS if field["group"] == "Chronic"}

ARTIFACTS = {
    "standardized_records.csv": Path("data/processed/standardized_records.csv"),
    "linked_records.csv": Path("data/processed/linked_records.csv"),
    "measurement_conflicts.csv": Path("data/processed/measurement_conflicts.csv"),
    "reliability_scored_records.csv": Path("data/processed/reliability_scored_records.csv"),
    "resolved_all_records.csv": Path("data/processed/resolved_all_records.csv"),
}

PIPELINE_STEPS = [
    ("standardize", "src.ingestion.standardizer"),
    ("detect_conflicts", "src.conflict_detection.measurement_conflict"),
    ("score_reliability", "src.resolution.reliability_scorer"),
    ("resolve", "src.resolution.bayesian_em"),
]
# `link_by_patient_id` runs between standardize and detect_conflicts. It is
# implemented locally because intake records already carry an explicit
# patient_id; fuzzy entity resolution would risk linking unrelated uploads.



class IntakeValidationError(Exception):
    def __init__(self, report: dict[str, Any]):
        super().__init__("Upload validation failed")
        self.report = report


class IntakeStateError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _intake_root() -> Path:
    configured = Path(
        os.environ.get("INTAKE_DIR", str(PROJECT_ROOT / "data" / "intake"))
    )
    return configured if configured.is_absolute() else PROJECT_ROOT / configured


def _workspace(upload_id: str) -> Path:
    return _intake_root() / upload_id


def _normalise_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).strip().lower()).strip()


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _records(frame: pd.DataFrame, columns: list[str], limit: int = 10) -> list[dict[str, Any]]:
    selected = [column for column in columns if column in frame.columns]
    if not selected:
        return []
    return _json_safe(
        frame[selected].head(limit).astype(object).where(frame[selected].notna(), None).to_dict(orient="records")
    )


def field_definitions() -> list[dict[str, Any]]:
    return [
        {
            "key": field["key"],
            "label": field["label"],
            "group": field["group"],
            "required": field["required"],
        }
        for field in FIELD_DEFINITIONS
    ]


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    """Return canonical field -> uploaded column suggestions."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    by_header = {_normalise_header(column): column for column in columns}

    for field in FIELD_DEFINITIONS:
        candidates = [field["key"], field["label"], *field["aliases"]]
        for candidate in candidates:
            column = by_header.get(_normalise_header(candidate))
            if column is not None and column not in used:
                mapping[field["key"]] = column
                used.add(column)
                break

    for field in FIELD_DEFINITIONS:
        if field["key"] in mapping:
            continue
        choices = [column for column in columns if column not in used]
        if not choices:
            continue
        query = " ".join([field["key"], field["label"], *field["aliases"]])
        match = fuzz_process.extractOne(
            query,
            choices,
            scorer=fuzz.token_set_ratio,
            score_cutoff=86,
        )
        if match is not None:
            mapping[field["key"]] = match[0]
            used.add(match[0])
    return mapping


def _decode_csv(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise IntakeValidationError(
        {"file_errors": ["The file is not valid UTF-8 or Windows-1252 text."]}
    )


def _read_dataframe(content: bytes) -> pd.DataFrame:
    text = _decode_csv(content)
    if not text.strip():
        raise IntakeValidationError({"file_errors": ["The CSV file is empty."]})

    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise IntakeValidationError({"file_errors": ["The CSV file has no header row."]})
    header = [str(column).strip() for column in header]
    if not header or any(not column for column in header):
        raise IntakeValidationError({"file_errors": ["Every CSV column must have a name."]})
    if len(header) != len(set(header)):
        duplicates = sorted({column for column in header if header.count(column) > 1})
        raise IntakeValidationError(
            {"file_errors": [f"Duplicate CSV columns: {', '.join(duplicates)}"]}
        )

    try:
        frame = pd.read_csv(
            io.StringIO(text),
            dtype=str,
            keep_default_na=False,
        )
    except Exception as error:
        raise IntakeValidationError(
            {"file_errors": [f"The CSV could not be parsed: {error}"]}
        ) from error
    frame.columns = [str(column).strip() for column in frame.columns]
    if frame.empty:
        raise IntakeValidationError({"file_errors": ["The CSV has a header but no data rows."]})
    if len(frame) > MAX_ROWS:
        raise IntakeValidationError(
            {"file_errors": [f"The CSV has {len(frame):,} rows; the limit is {MAX_ROWS:,}."]}
        )
    return frame


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass
    return str(value).strip().lower() in {"", "na", "n/a", "null", "none", "nan"}


def _normalise_bool(value: Any) -> Any:
    if _is_blank(value):
        return None
    text = str(value).strip().lower()
    if text in {"yes", "y", "true", "1", "present", "positive"}:
        return 1
    if text in {"no", "n", "false", "0", "absent", "negative"}:
        return 0
    try:
        number = float(text)
        return int(number) if number.is_integer() else number
    except ValueError:
        return None


def _normalise_cadre(value: Any) -> str:
    text = str(value).strip().upper()
    aliases = {
        "AWW": "ANGANWADI",
        "ANGANWADI WORKER": "ANGANWADI",
        "PHC DOCTOR": "PHC",
        "PRIMARY HEALTH CENTRE": "PHC",
    }
    return aliases.get(text, text)


def _infer_domain(mapped_fields: set[str], default_domain: str | None) -> str | None:
    child_hits = mapped_fields & CHILD_FIELDS
    chronic_hits = mapped_fields & CHRONIC_FIELDS
    if child_hits and chronic_hits:
        return default_domain if default_domain in DOMAINS else None
    if child_hits:
        return "child"
    if chronic_hits:
        return "chronic"
    if default_domain in DOMAINS:
        return default_domain
    return "maternal"


def _mapping_report(
    frame: pd.DataFrame,
    mapping: dict[str, str],
    default_domain: str | None,
    upload_id: str,
) -> tuple[pd.DataFrame | None, dict[str, Any], bool]:
    columns = [str(column) for column in frame.columns]
    report: dict[str, Any] = {
        "row_count": int(len(frame)),
        "valid_rows": 0,
        "invalid_rows": [],
        "missing_required_fields": [],
        "unknown_fields": [],
        "unknown_columns": [],
        "duplicate_columns": [],
        "unmapped_columns": [],
        "warnings": [],
        "domain_counts": {},
        "inferred_domain": None,
    }

    if not isinstance(mapping, dict):
        report["file_errors"] = ["Mapping must be an object of expected field -> uploaded column."]
        return None, report, False

    clean_mapping: dict[str, str] = {}
    for canonical, uploaded in mapping.items():
        canonical = str(canonical)
        uploaded = str(uploaded) if uploaded is not None else ""
        if not uploaded:
            continue
        if canonical not in FIELD_BY_KEY:
            report["unknown_fields"].append(canonical)
            continue
        if uploaded not in columns:
            report["unknown_columns"].append(uploaded)
            continue
        clean_mapping[canonical] = uploaded

    duplicates = sorted(
        {column for column in clean_mapping.values() if list(clean_mapping.values()).count(column) > 1}
    )
    report["duplicate_columns"] = duplicates
    report["missing_required_fields"] = [
        field for field in REQUIRED_FIELDS if field not in clean_mapping
    ]
    report["unmapped_columns"] = sorted(
        column for column in columns if column not in set(clean_mapping.values())
    )

    if (
        report["missing_required_fields"]
        or report["unknown_fields"]
        or report["unknown_columns"]
        or report["duplicate_columns"]
    ):
        return None, report, False

    mapped_fields = set(clean_mapping)
    has_domain_column = "domain" in clean_mapping
    inferred = _infer_domain(mapped_fields, default_domain)
    if inferred is None and not has_domain_column:
        report["file_errors"] = [
            "The mapped columns mix child and chronic fields. Choose a default domain."
        ]
        return None, report, False
    if has_domain_column:
        # A mapped domain column can legitimately contain several domains.
        # Only blank/invalid row values need a fallback.
        inferred = (
            default_domain
            if default_domain in DOMAINS
            else (inferred or "maternal")
        )
    report["inferred_domain"] = inferred

    canonical = pd.DataFrame(index=frame.index)
    for canonical_field, uploaded in clean_mapping.items():
        canonical[canonical_field] = frame[uploaded].map(
            lambda value: str(value).strip() if not _is_blank(value) else ""
        )

    for required in REQUIRED_FIELDS:
        if required not in canonical.columns:
            canonical[required] = ""

    if "domain" in canonical.columns:
        domains = canonical["domain"].map(lambda value: str(value).strip().lower())
        invalid_domain = ~domains.isin(DOMAINS)
        for row_index in canonical.index[invalid_domain]:
            report["warnings"].append(
                {
                    "row": int(row_index) + 2,
                    "field": "domain",
                    "message": f"Unknown domain; using {inferred}.",
                }
            )
        canonical["domain"] = domains.where(~invalid_domain, inferred)
    else:
        canonical["domain"] = inferred

    canonical["cadre"] = canonical["cadre"].map(_normalise_cadre)

    numeric_warnings = []
    for field in FIELD_DEFINITIONS:
        key = field["key"]
        if key not in canonical.columns or key in {"patient_id", "name", "district", "village", "taluk", "cadre", "domain"}:
            continue
        if key in BOOL_FIELDS:
            canonical[key] = canonical[key].map(_normalise_bool)
        elif key in ALL_NUMERIC:
            original = canonical[key].copy()
            canonical[key] = pd.to_numeric(canonical[key], errors="coerce")
            for row_index in canonical.index:
                if not _is_blank(original.loc[row_index]) and pd.isna(canonical.loc[row_index, key]):
                    numeric_warnings.append(
                        {
                            "row": int(row_index) + 2,
                            "field": key,
                            "message": "Non-numeric value replaced with blank.",
                        }
                    )
    report["warnings"].extend(numeric_warnings[:100])

    invalid_rows = []
    for row_index in canonical.index:
        errors = []
        for required in REQUIRED_FIELDS:
            if _is_blank(canonical.loc[row_index, required]):
                errors.append(f"{required} is required")
        if errors:
            invalid_rows.append({"row": int(row_index) + 2, "errors": errors})
    report["invalid_rows"] = invalid_rows
    report["valid_rows"] = int(len(canonical) - len(invalid_rows))
    report["domain_counts"] = {
        str(key): int(value)
        for key, value in canonical["domain"].value_counts().items()
    }

    if "source_record_id" in canonical.columns:
        generated = canonical["source_record_id"].map(_is_blank)
    else:
        canonical["source_record_id"] = ""
        generated = pd.Series(True, index=canonical.index)
    for row_index in canonical.index[generated]:
        canonical.loc[row_index, "source_record_id"] = (
            f"INTAKE-{upload_id[:8]}-{int(row_index) + 1}"
        )

    duplicate_source_ids = (
        canonical.loc[~canonical["source_record_id"].map(_is_blank), "source_record_id"]
        .duplicated(keep=False)
    )
    if duplicate_source_ids.any():
        report["warnings"].append(
            {
                "row": None,
                "field": "source_record_id",
                "message": "Repeated source_record_id values were found; they remain allowed for now.",
            }
        )

    canonical["true_high_risk"] = 0
    canonical["true_high_risk_reason"] = ""
    canonical["intake_upload_id"] = upload_id

    return canonical, report, not invalid_rows


def public_upload(upload: dict[str, Any]) -> dict[str, Any]:
    if upload is None:
        return {}
    public = {
        key: upload.get(key)
        for key in (
            "upload_id",
            "original_filename",
            "status",
            "step",
            "created_by",
            "created_at",
            "updated_at",
            "columns",
            "row_count",
            "mapping",
            "validation",
            "results",
            "steps",
            "error_message",
        )
    }
    public["suggested_mapping"] = suggest_mapping(upload.get("columns") or [])
    return public


def create_upload(content: bytes, filename: str, created_by: str) -> dict[str, Any]:
    safe_name = Path(filename or "upload.csv").name
    if not safe_name.lower().endswith(".csv"):
        raise IntakeValidationError({"file_errors": ["Only .csv files are supported."]})
    if not content:
        raise IntakeValidationError({"file_errors": ["The uploaded file is empty."]})
    if len(content) > MAX_UPLOAD_BYTES:
        raise IntakeValidationError(
            {
                "file_errors": [
                    f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
                ]
            }
        )

    frame = _read_dataframe(content)
    upload_id = uuid.uuid4().hex
    workspace = _workspace(upload_id)
    (workspace / "data" / "synthetic").mkdir(parents=True, exist_ok=True)
    (workspace / "data" / "processed").mkdir(parents=True, exist_ok=True)
    (workspace / "source.csv").write_bytes(content)

    columns = [str(column) for column in frame.columns]
    suggested = suggest_mapping(columns)
    _, validation, _ = _mapping_report(frame, suggested, None, upload_id)
    return public_upload(
        intake_store.create_upload(
            upload_id=upload_id,
            original_filename=safe_name,
            created_by=created_by,
            workspace_path=str(workspace),
            columns=columns,
            row_count=int(len(frame)),
            validation=validation,
        )
    )


def prepare_processing(
    upload_id: str,
    mapping: dict[str, str],
    default_domain: str | None,
) -> dict[str, Any]:
    upload = intake_store.get_upload(upload_id)
    if upload is None:
        raise KeyError(upload_id)
    if upload["status"] in {"queued", "processing", "completed"}:
        raise IntakeStateError(f"Upload is already {upload['status']}.")

    workspace = Path(upload["workspace_path"])
    source_path = workspace / "source.csv"
    if not source_path.is_file():
        raise IntakeStateError("The stored source file is missing.")

    try:
        frame = _read_dataframe(source_path.read_bytes())
        canonical, report, rows_valid = _mapping_report(
            frame, mapping, default_domain, upload_id
        )
    except IntakeValidationError as error:
        intake_store.update_upload(
            upload_id,
            status="validation_failed",
            step="validation_failed",
            mapping=mapping,
            validation=error.report,
            results={},
            error_message="The upload did not pass validation.",
        )
        raise
    if canonical is None or not rows_valid:
        intake_store.update_upload(
            upload_id,
            status="validation_failed",
            step="validation_failed",
            mapping=mapping,
            validation=report,
            results={},
            error_message="The upload did not pass validation.",
        )
        raise IntakeValidationError(report)

    unified_path = workspace / "data" / "synthetic" / "unified_health_records.csv"
    canonical.to_csv(unified_path, index=False)
    updated = intake_store.update_upload(
        upload_id,
        status="queued",
        step="queued",
        mapping=mapping,
        validation=report,
        results={},
        steps=[],
        error_message="",
    )
    return public_upload(updated)


def _run_step(
    step: str,
    module: str,
    workspace: Path,
) -> dict[str, Any]:
    environment = os.environ.copy()
    existing_path = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = (
        str(PROJECT_ROOT)
        if not existing_path
        else str(PROJECT_ROOT) + os.pathsep + existing_path
    )
    environment["PYTHONIOENCODING"] = "utf-8"
    started = time.monotonic()
    completed = subprocess.run(
        [sys.executable, "-m", module],
        cwd=str(workspace),
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    duration = round(time.monotonic() - started, 2)
    result = {
        "step": step,
        "module": module,
        "returncode": completed.returncode,
        "seconds": duration,
        "stdout_tail": completed.stdout[-3000:],
        "stderr_tail": completed.stderr[-3000:],
    }
    if completed.returncode != 0:
        raise RuntimeError(
            f"{step} failed with exit code {completed.returncode}: "
            f"{completed.stderr[-1000:] or completed.stdout[-1000:]}"
        )
    return result


def _create_linked_records(workspace: Path, upload_id: str) -> dict[str, Any]:
    standard_path = workspace / "data" / "processed" / "standardized_records.csv"
    frame = pd.read_csv(standard_path, low_memory=False)
    if frame.empty:
        raise RuntimeError("Standardization produced no records.")
    frame["unified_patient_id"] = frame["patient_id"].astype(str).map(
        lambda patient_id: f"INTAKE_{upload_id[:8]}_{patient_id}"
    )
    frame.to_csv(workspace / "data" / "processed" / "linked_records.csv", index=False)
    return {
        "step": "link_by_patient_id",
        "module": "intake explicit patient_id linkage",
        "returncode": 0,
        "seconds": 0,
        "stdout_tail": f"Linked {len(frame):,} source rows by patient_id.",
        "stderr_tail": "",
    }


def _read_if_exists(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame()
    return pd.read_csv(path, low_memory=False)


def _summarize(workspace: Path) -> dict[str, Any]:
    processed = workspace / "data" / "processed"
    standardized = _read_if_exists(processed / "standardized_records.csv")
    conflicts = _read_if_exists(processed / "measurement_conflicts.csv")
    resolved = _read_if_exists(processed / "resolved_all_records.csv")

    conflict_rows = conflicts.copy()
    if "has_conflict" in conflict_rows.columns:
        has_conflict = conflict_rows["has_conflict"].astype(str).str.lower().isin(
            {"true", "1", "yes"}
        )
    else:
        has_conflict = pd.Series(False, index=conflict_rows.index)

    conflict_types: dict[str, int] = {}
    if "conflict_types" in conflict_rows.columns:
        for value in conflict_rows.loc[has_conflict, "conflict_types"].dropna():
            for conflict_type in str(value).split(","):
                conflict_type = conflict_type.strip()
                if conflict_type and conflict_type != "no_conflict":
                    conflict_types[conflict_type] = conflict_types.get(conflict_type, 0) + 1

    domain_counts: dict[str, int] = {}
    if "domain" in standardized.columns:
        domain_counts = {
            str(key): int(value)
            for key, value in standardized["domain"].value_counts().items()
        }

    artifacts = []
    for name, relative in ARTIFACTS.items():
        path = workspace / relative
        if path.is_file():
            artifacts.append(
                {
                    "name": name,
                    "bytes": path.stat().st_size,
                    "rows": int(len(pd.read_csv(path, low_memory=False))),
                }
            )

    return {
        "rows_processed": int(len(standardized)),
        "unique_patients": int(standardized["patient_id"].nunique())
        if "patient_id" in standardized.columns
        else 0,
        "conflict_rows": int(len(conflict_rows)),
        "patients_with_conflicts": int(has_conflict.sum()),
        "conflict_rate": round(float(has_conflict.mean()), 4) if len(conflict_rows) else 0.0,
        "conflict_type_counts": [
            {"label": key, "count": count}
            for key, count in sorted(conflict_types.items(), key=lambda item: (-item[1], item[0]))
        ],
        "resolved_patients": int(len(resolved)),
        "domain_counts": domain_counts,
        "preview": {
            "standardized": _records(
                standardized,
                [
                    "patient_id",
                    "name",
                    "district",
                    "village",
                    "domain",
                    "cadre",
                    "source_record_id",
                    "haemoglobin_gdl",
                    "systolic_bp",
                    "weight_kg",
                    "weight_child_kg",
                    "muac_cm",
                    "hba1c",
                    "fasting_blood_sugar",
                ],
            ),
            "conflicts": _records(
                conflict_rows,
                [
                    "patient_id",
                    "name",
                    "district",
                    "village",
                    "domain",
                    "num_conflicts",
                    "conflict_types",
                    "has_conflict",
                ],
            ),
            "resolved": _records(
                resolved,
                [
                    "patient_id",
                    "domain",
                    "district",
                    "village",
                    "sources_used",
                    "haemoglobin_gdl",
                    "systolic_bp",
                    "weight_kg",
                    "weight_child_kg",
                    "muac_cm",
                    "hba1c",
                    "fasting_blood_sugar",
                ],
            ),
        },
        "artifacts": artifacts,
        "note": (
            "This is an isolated intake workspace. Results are not merged into the "
            "baseline dataset or conflict queue."
        ),
    }


def run_pipeline(upload_id: str) -> None:
    upload = intake_store.get_upload(upload_id)
    if upload is None:
        return
    workspace = Path(upload["workspace_path"])
    steps: list[dict[str, Any]] = []
    try:
        intake_store.update_upload(
            upload_id, status="processing", step="standardize", error_message=""
        )
        steps.append(_run_step("standardize", "src.ingestion.standardizer", workspace))
        intake_store.update_upload(upload_id, steps=steps)

        intake_store.update_upload(upload_id, step="link_by_patient_id")
        steps.append(_create_linked_records(workspace, upload_id))
        intake_store.update_upload(upload_id, steps=steps)

        for step, module in PIPELINE_STEPS[1:]:
            intake_store.update_upload(upload_id, step=step)
            steps.append(_run_step(step, module, workspace))
            intake_store.update_upload(upload_id, steps=steps)

        intake_store.update_upload(upload_id, step="summarize")
        results = _summarize(workspace)
        steps.append(
            {
                "step": "summarize",
                "module": "intake result summary",
                "returncode": 0,
                "seconds": 0,
                "stdout_tail": "Intake workspace summary created.",
                "stderr_tail": "",
            }
        )
        intake_store.update_upload(
            upload_id,
            status="completed",
            step="completed",
            results=results,
            steps=steps,
            error_message="",
        )
    except Exception as error:
        intake_store.update_upload(
            upload_id,
            status="failed",
            step="failed",
            steps=steps,
            error_message=str(error)[:2000],
        )


def get_artifact_path(upload_id: str, artifact_name: str) -> Path | None:
    upload = intake_store.get_upload(upload_id)
    if upload is None:
        return None
    relative = ARTIFACTS.get(artifact_name)
    if relative is None:
        return None
    path = Path(upload["workspace_path"]) / relative
    return path if path.is_file() else None
