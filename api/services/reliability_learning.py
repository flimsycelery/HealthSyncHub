import math
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from api.services import reliability_store
from api.services.audit_store import decode_manual_overrides, read_audit_log
from api.services.conflict_services import CONFLICT_VALUE_FIELDS
from api.services.data_loader import (
    DATA_PROCESSED_DIR,
    FEATURES,
    RELIABILITY,
    RESOLVED,
)
from api.services.risk_assessment import OVERRIDE_FEATURE_FIELDS
from src.conflict_detection.measurement_conflict import THRESHOLDS
from src.ingestion.standardizer import BOOL_FIELDS

METHOD = "beta_binomial_review_feedback"
PRIOR_STRENGTH = 20.0
MIN_EVIDENCE = 5

CATEGORICAL_FIELDS = set(BOOL_FIELDS) | {
    "chronic_condition",
    "sam_status",
    "treatment_category",
    "treatment_phase",
    "dots_provider",
    "sputum_smear_result",
    "genexpert_result",
    "chest_xray_result",
    "medication_name",
    "urine_albumin",
}

# The shared conflict mapping omits a few field labels used by the detector.
EXTRA_CONFLICT_FIELDS = {
    "child_haemoglobin_conflict": ("haemoglobin_child", "Child haemoglobin"),
}

FIELD_TO_OVERRIDE: dict[str, str] = {}
for _override_key, _field in OVERRIDE_FEATURE_FIELDS.items():
    FIELD_TO_OVERRIDE.setdefault(_field, _override_key)


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _normalise_categorical(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip().lower()
    if text in {"", "na", "n/a", "null", "none", "nan"}:
        return None
    if text in {"1", "1.0", "yes", "y", "true", "present", "positive"}:
        return "yes"
    if text in {"0", "0.0", "no", "n", "false", "absent", "negative"}:
        return "no"
    return text


def _numeric(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _field_spec(domain: str, field: str) -> tuple[str, float | None] | None:
    threshold = THRESHOLDS.get(domain, {}).get(field)
    if threshold is not None:
        return ("numeric", float(threshold))
    if field in CATEGORICAL_FIELDS:
        return ("categorical", None)
    return None


def _resolved_frames() -> dict[str, pd.DataFrame]:
    frames = {"maternal": RESOLVED}
    for domain in ("child", "chronic"):
        path = DATA_PROCESSED_DIR / f"resolved_{domain}_records.csv"
        if path.is_file():
            frames[domain] = pd.read_csv(path, low_memory=False)
        else:
            frames[domain] = pd.DataFrame()
    return frames


def _lookup_by_patient(frame: pd.DataFrame) -> dict[str, Any]:
    if frame is None or frame.empty or "patient_id" not in frame.columns:
        return {}
    return {
        str(row["patient_id"]): row
        for _, row in frame.iterrows()
    }


def _prior_lookup(reliability: pd.DataFrame) -> dict[tuple[str, str], float]:
    if reliability.empty or not {"cadre", "domain", "source_reliability"}.issubset(reliability.columns):
        return {}
    frame = reliability.copy()
    frame["cadre"] = frame["cadre"].astype(str).str.upper().str.strip()
    frame["domain"] = frame["domain"].astype(str).str.lower().str.strip()
    means = frame.groupby(["cadre", "domain"])["source_reliability"].mean()
    return {
        (str(cadre), str(domain)): float(value)
        for (cadre, domain), value in means.items()
    }


def compute_learning(
    audit: pd.DataFrame,
    features: pd.DataFrame = FEATURES,
    reliability: pd.DataFrame = RELIABILITY,
    resolved_by_domain: dict[str, pd.DataFrame] | None = None,
    prior_strength: float = PRIOR_STRENGTH,
    min_evidence: int = MIN_EVIDENCE,
) -> dict[str, Any]:
    """Compute prior-shrunk source weights from confirmed review decisions.

    Only rows in the review audit with a reviewer and timestamp are used.
    Manual overrides take precedence over the resolved dataset. Fields whose
    final value or tolerance cannot be determined are skipped.
    """
    resolved_by_domain = resolved_by_domain if resolved_by_domain is not None else _resolved_frames()
    priors = _prior_lookup(reliability)
    feature_lookup = _lookup_by_patient(features)
    source_lookup: dict[str, pd.DataFrame] = {}
    if reliability is not None and not reliability.empty and "patient_id" in reliability.columns:
        source_lookup = {
            str(patient_id): group
            for patient_id, group in reliability.groupby("patient_id")
        }
    resolved_lookup = {
        domain: _lookup_by_patient(frame)
        for domain, frame in resolved_by_domain.items()
    }

    counts: dict[tuple[str, str], list[int]] = {}
    evidence_total = 0
    skipped_fields = 0

    if audit is not None and not audit.empty:
        for _, record in audit.iterrows():
            patient_id = str(record.get("patient_id") or "").strip()
            reviewer = str(record.get("resolved_by") or "").strip()
            resolved_at = str(record.get("resolved_at") or "").strip()
            if not patient_id or not reviewer or not resolved_at:
                continue

            feature = feature_lookup.get(patient_id)
            domain = (
                str(feature.get("domain")).strip().lower()
                if feature is not None and feature.get("domain") is not None
                else ""
            )
            conflict_types = str(record.get("conflict_types") or "")
            if not conflict_types.strip():
                continue
            overrides = decode_manual_overrides(record.get("manual_overrides", ""))
            if not isinstance(overrides, dict):
                overrides = {}

            sources = source_lookup.get(patient_id)
            if sources is None or sources.empty:
                continue

            for conflict_type in conflict_types.split(","):
                conflict_type = conflict_type.strip()
                if not conflict_type or conflict_type == "no_conflict":
                    continue
                mapping = CONFLICT_VALUE_FIELDS.get(conflict_type) or EXTRA_CONFLICT_FIELDS.get(conflict_type)
                if mapping is None:
                    skipped_fields += 1
                    continue
                field = mapping[0]

                final_value = None
                override_key = FIELD_TO_OVERRIDE.get(field)
                if override_key and override_key in overrides:
                    final_value = overrides[override_key]
                else:
                    resolved = resolved_lookup.get(domain, {}).get(patient_id)
                    if resolved is not None and field in resolved.index:
                        final_value = _json_value(resolved.get(field))
                if final_value is None:
                    skipped_fields += 1
                    continue

                spec = _field_spec(domain, field)
                if spec is None:
                    skipped_fields += 1
                    continue
                kind, tolerance = spec

                if kind == "numeric":
                    final_number = _numeric(final_value)
                    if final_number is None:
                        skipped_fields += 1
                        continue
                else:
                    final_category = _normalise_categorical(final_value)
                    if final_category is None:
                        skipped_fields += 1
                        continue

                for _, source in sources.iterrows():
                    cadre = str(source.get("cadre") or "").strip().upper()
                    source_domain = str(source.get("domain") or domain).strip().lower()
                    if not cadre or not source_domain:
                        continue
                    source_value = source.get(field)
                    if kind == "numeric":
                        source_number = _numeric(source_value)
                        if source_number is None:
                            continue
                        success = abs(source_number - final_number) < tolerance
                    else:
                        source_category = _normalise_categorical(source_value)
                        if source_category is None:
                            continue
                        success = source_category == final_category

                    key = (cadre, source_domain)
                    counts.setdefault(key, [0, 0])
                    counts[key][0 if success else 1] += 1
                    evidence_total += 1

    keys = set(priors) | set(counts)
    rows = []
    supported_rows = 0
    for cadre, domain in sorted(keys):
        prior = float(priors.get((cadre, domain), 0.5))
        successes, failures = counts.get((cadre, domain), [0, 0])
        evidence_count = successes + failures
        learned = (
            (prior * prior_strength + successes)
            / (prior_strength + evidence_count)
        )
        learned = round(max(0.10, min(0.99, learned)), 4)
        supported = evidence_count >= min_evidence
        if not supported:
            confidence = "insufficient"
        elif evidence_count >= 30:
            confidence = "high"
        elif evidence_count >= 10:
            confidence = "medium"
        else:
            confidence = "low"
        if supported:
            supported_rows += 1
        rows.append(
            {
                "cadre": cadre,
                "domain": domain,
                "prior_weight": round(prior, 4),
                "learned_weight": learned,
                "successes": int(successes),
                "failures": int(failures),
                "evidence_count": int(evidence_count),
                "supported": supported,
                "confidence": confidence,
                "prior_source": "mean_static_weight",
            }
        )

    return {
        "rows": rows,
        "evidence_count": int(evidence_total),
        "supported_rows": int(supported_rows),
        "skipped_fields": int(skipped_fields),
        "method": METHOD,
        "prior_strength": prior_strength,
        "min_evidence": min_evidence,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def recompute(created_by: str, note: str = "") -> dict[str, Any]:
    result = compute_learning(read_audit_log())
    return reliability_store.create_version(
        created_by=created_by,
        method=result["method"],
        rows=result["rows"],
        evidence_count=result["evidence_count"],
        supported_rows=result["supported_rows"],
        note=note,
    )
