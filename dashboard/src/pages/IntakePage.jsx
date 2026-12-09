import React, { useCallback, useEffect, useMemo, useState } from "react";
import api from "../api/client";
import { formatDateTime } from "../utils/formatDate";

const PANEL = {
  background: "#0f1623",
  border: "1px solid rgba(255,255,255,0.07)",
  borderRadius: 12,
  padding: 20,
};

const INPUT = {
  background: "rgba(255,255,255,0.04)",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 8,
  padding: "9px 12px",
  color: "#e2e8f0",
  fontSize: 13,
  outline: "none",
};

const STATUS_STYLES = {
  awaiting_mapping: { label: "Awaiting mapping", color: "#93c5fd", background: "rgba(59,130,246,0.12)" },
  queued: { label: "Queued", color: "#fcd34d", background: "rgba(245,158,11,0.12)" },
  processing: { label: "Processing", color: "#fcd34d", background: "rgba(245,158,11,0.12)" },
  completed: { label: "Completed", color: "#6ee7b7", background: "rgba(16,185,129,0.12)" },
  validation_failed: { label: "Validation failed", color: "#fca5a5", background: "rgba(239,68,68,0.12)" },
  failed: { label: "Processing failed", color: "#fca5a5", background: "rgba(239,68,68,0.12)" },
};

function StatusBadge({ status }) {
  const style = STATUS_STYLES[status] || {
    label: status || "Unknown",
    color: "#cbd5e1",
    background: "rgba(148,163,184,0.12)",
  };
  return (
    <span style={{
      display: "inline-flex",
      alignItems: "center",
      gap: 6,
      background: style.background,
      color: style.color,
      border: `1px solid ${style.color}33`,
      borderRadius: 20,
      padding: "4px 10px",
      fontSize: 11,
      fontWeight: 700,
    }}>
      <span style={{ width: 6, height: 6, borderRadius: "50%", background: style.color }} />
      {style.label}
    </span>
  );
}

function Metric({ label, value, note }) {
  return (
    <article style={{ ...PANEL, padding: 16 }}>
      <p style={{ color: "#94a3b8", fontSize: 10, letterSpacing: 1, margin: 0 }}>{label}</p>
      <strong style={{ display: "block", color: "white", fontSize: 24, margin: "7px 0 3px" }}>
        {value}
      </strong>
      {note && <p style={{ color: "#64748b", fontSize: 11, margin: 0 }}>{note}</p>}
    </article>
  );
}

function PreviewTable({ title, rows }) {
  if (!rows || rows.length === 0) return null;
  const columns = Object.keys(rows[0]);
  return (
    <section style={{ display: "grid", gap: 8 }}>
      <h3 style={{ color: "white", fontSize: 14, margin: 0 }}>{title}</h3>
      <div style={{ overflowX: "auto", border: "1px solid rgba(255,255,255,0.07)", borderRadius: 10 }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12, color: "#cbd5e1", minWidth: 560 }}>
          <thead>
            <tr style={{ color: "#94a3b8", textAlign: "left" }}>
              {columns.map(column => (
                <th key={column} scope="col" style={{ padding: "9px 10px", whiteSpace: "nowrap" }}>{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index} style={{ borderTop: "1px solid rgba(255,255,255,0.06)" }}>
                {columns.map(column => (
                  <td key={column} style={{ padding: "8px 10px", whiteSpace: "nowrap" }}>
                    {row[column] === null || row[column] === undefined ? "—" : String(row[column])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ValidationReport({ validation }) {
  if (!validation) return null;
  const missing = validation.missing_required_fields || [];
  const invalidRows = validation.invalid_rows || [];
  const warnings = validation.warnings || [];
  const fileErrors = validation.file_errors || [];
  const unknownFields = validation.unknown_fields || [];
  const unknownColumns = validation.unknown_columns || [];
  const duplicateColumns = validation.duplicate_columns || [];

  return (
    <section style={{ ...PANEL, display: "grid", gap: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>Validation report</h2>
        <span style={{ color: "#94a3b8", fontSize: 12 }}>
          {(validation.valid_rows ?? 0).toLocaleString()} valid · {invalidRows.length.toLocaleString()} invalid
          · {(validation.row_count ?? 0).toLocaleString()} total
        </span>
      </div>

      {fileErrors.length > 0 && (
        <div style={{ color: "#fca5a5", fontSize: 13 }}>
          {fileErrors.map((error, index) => <div key={index}>• {error}</div>)}
        </div>
      )}

      {missing.length > 0 && (
        <div style={{ color: "#fca5a5", fontSize: 13 }}>
          <strong>Required fields not mapped:</strong> {missing.join(", ")}
        </div>
      )}

      {(unknownFields.length > 0 || unknownColumns.length > 0 || duplicateColumns.length > 0) && (
        <div style={{ color: "#fca5a5", fontSize: 13 }}>
          {unknownFields.length > 0 && <div>Unknown expected fields: {unknownFields.join(", ")}</div>}
          {unknownColumns.length > 0 && <div>Columns not found in file: {unknownColumns.join(", ")}</div>}
          {duplicateColumns.length > 0 && <div>Columns mapped more than once: {duplicateColumns.join(", ")}</div>}
        </div>
      )}

      {invalidRows.length > 0 && (
        <div style={{ color: "#fca5a5", fontSize: 12 }}>
          <strong>Rows needing correction:</strong>
          {invalidRows.slice(0, 20).map(item => (
            <div key={item.row}>Row {item.row}: {item.errors.join("; ")}</div>
          ))}
          {invalidRows.length > 20 && <div>…and {invalidRows.length - 20} more.</div>}
        </div>
      )}

      {warnings.length > 0 && (
        <div style={{ color: "#fcd34d", fontSize: 12 }}>
          <strong>Warnings:</strong>
          {warnings.slice(0, 20).map((warning, index) => (
            <div key={index}>
              {warning.row ? `Row ${warning.row}: ` : ""}{warning.message}
            </div>
          ))}
          {warnings.length > 20 && <div>…and {warnings.length - 20} more.</div>}
        </div>
      )}

      {validation.domain_counts && Object.keys(validation.domain_counts).length > 0 && (
        <div style={{ color: "#94a3b8", fontSize: 12 }}>
          Domains: {Object.entries(validation.domain_counts).map(([key, value]) => `${key} ${value}`).join(" · ")}
        </div>
      )}
    </section>
  );
}

function MappingEditor({ fields, columns, mapping, onChange, defaultDomain, setDefaultDomain }) {
  const grouped = useMemo(() => {
    const groups = new Map();
    fields.forEach(field => {
      if (!groups.has(field.group)) groups.set(field.group, []);
      groups.get(field.group).push(field);
    });
    return Array.from(groups.entries());
  }, [fields]);

  return (
    <section style={{ ...PANEL, display: "grid", gap: 12 }}>
      <div>
        <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>Map upload columns</h2>
        <p style={{ color: "#64748b", fontSize: 12, margin: "5px 0 0" }}>
          Required fields are marked *. Unmapped optional fields stay blank. Rows with the same Patient ID are treated as
          multiple source records for that patient inside this upload only.
        </p>
      </div>

      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <label htmlFor="intake-default-domain" style={{ color: "#94a3b8", fontSize: 12 }}>
          Default domain when no domain column is mapped
        </label>
        <select
          id="intake-default-domain"
          value={defaultDomain}
          onChange={event => setDefaultDomain(event.target.value)}
          style={INPUT}
        >
          <option value="">Infer from mapped fields</option>
          <option value="maternal">Maternal</option>
          <option value="child">Child</option>
          <option value="chronic">Chronic</option>
        </select>
      </div>

      <div style={{ maxHeight: 520, overflowY: "auto", display: "grid", gap: 16, paddingRight: 4 }}>
        {grouped.map(([group, groupFields]) => (
          <div key={group} style={{ display: "grid", gap: 6 }}>
            <h3 style={{ color: "#93c5fd", fontSize: 12, margin: 0, letterSpacing: 0.5 }}>{group}</h3>
            {groupFields.map(field => (
              <div
                key={field.key}
                style={{
                  display: "grid",
                  gridTemplateColumns: "minmax(150px, 1.1fr) minmax(180px, 1fr)",
                  gap: 10,
                  alignItems: "center",
                  padding: "5px 0",
                  borderBottom: "1px solid rgba(255,255,255,0.04)",
                }}
              >
                <label htmlFor={`map-${field.key}`} style={{ color: field.required ? "#e2e8f0" : "#94a3b8", fontSize: 12 }}>
                  {field.label}{field.required ? " *" : ""}
                  <span style={{ display: "block", color: "#475569", fontSize: 10 }}>{field.key}</span>
                </label>
                <select
                  id={`map-${field.key}`}
                  value={mapping[field.key] || ""}
                  onChange={event => onChange(field.key, event.target.value)}
                  style={INPUT}
                >
                  <option value="">Not mapped</option>
                  {columns.map(column => (
                    <option key={column} value={column}>{column}</option>
                  ))}
                </select>
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

function Results({ upload }) {
  const results = upload.results || {};
  const artifacts = results.artifacts || [];
  const baseUrl = api.defaults.baseURL || "";

  return (
    <section style={{ display: "grid", gap: 14 }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 10 }}>
        <Metric label="SOURCE ROWS" value={(results.rows_processed ?? 0).toLocaleString()} note="Rows processed in this workspace" />
        <Metric label="UNIQUE PATIENTS" value={(results.unique_patients ?? 0).toLocaleString()} note="Explicit patient IDs" />
        <Metric label="PATIENTS WITH CONFLICTS" value={(results.patients_with_conflicts ?? 0).toLocaleString()} note={`${((results.conflict_rate ?? 0) * 100).toFixed(1)}% of patients`} />
        <Metric label="RESOLVED PATIENTS" value={(results.resolved_patients ?? 0).toLocaleString()} note="Bayesian resolution output" />
      </div>

      <section style={{ ...PANEL, display: "grid", gap: 10 }}>
        <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>Processing results</h2>
        <p style={{ color: "#64748b", fontSize: 12, margin: 0 }}>{results.note}</p>
        {results.conflict_type_counts?.length > 0 ? (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {results.conflict_type_counts.map(item => (
              <span key={item.label} style={{
                background: "rgba(239,68,68,0.09)",
                color: "#fca5a5",
                border: "1px solid rgba(239,68,68,0.2)",
                borderRadius: 20,
                padding: "5px 10px",
                fontSize: 11,
              }}>
                {item.label.replace(/_/g, " ")}: {item.count}
              </span>
            ))}
          </div>
        ) : (
          <p style={{ color: "#94a3b8", fontSize: 12, margin: 0 }}>No measurement conflicts were detected in this upload.</p>
        )}
        {artifacts.length > 0 && (
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 4 }}>
            {artifacts.map(artifact => (
              <a
                key={artifact.name}
                href={`${baseUrl}/intake/uploads/${upload.upload_id}/artifacts/${artifact.name}`}
                style={{ color: "#93c5fd", fontSize: 12 }}
              >
                {artifact.name} ({artifact.rows.toLocaleString()} rows)
              </a>
            ))}
          </div>
        )}
      </section>

      {results.preview?.standardized?.length > 0 && (
        <PreviewTable title="Standardized preview" rows={results.preview.standardized} />
      )}
      {results.preview?.conflicts?.length > 0 && (
        <PreviewTable title="Conflict preview" rows={results.preview.conflicts} />
      )}
      {results.preview?.resolved?.length > 0 && (
        <PreviewTable title="Resolved preview" rows={results.preview.resolved} />
      )}
    </section>
  );
}

export default function IntakePage({ canUpload = false }) {
  const [fields, setFields] = useState([]);
  const [uploads, setUploads] = useState([]);
  const [selected, setSelected] = useState(null);
  const [file, setFile] = useState(null);
  const [mapping, setMapping] = useState({});
  const [defaultDomain, setDefaultDomain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadUploads = useCallback(async () => {
    try {
      const response = await api.get("/intake/uploads");
      setUploads(response.data.uploads || []);
    } catch {
      setError("Recent uploads could not be loaded.");
    }
  }, []);

  useEffect(() => {
    api.get("/intake/fields")
      .then(response => setFields(response.data.fields || []))
      .catch(() => setError("Intake field metadata could not be loaded."));
    loadUploads();
  }, [loadUploads]);

  useEffect(() => {
    if (!selected || !["queued", "processing"].includes(selected.status)) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const response = await api.get(`/intake/uploads/${selected.upload_id}`);
        setSelected(response.data);
        if (["completed", "failed", "validation_failed"].includes(response.data.status)) {
          window.clearInterval(timer);
          loadUploads();
        }
      } catch {
        // Keep polling; a transient failure should not hide the current status.
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [selected?.upload_id, selected?.status, loadUploads]);

  const selectUpload = useCallback(async upload => {
    setError("");
    setNotice("");
    try {
      const response = await api.get(`/intake/uploads/${upload.upload_id}`);
      const detail = response.data;
      setSelected(detail);
      setMapping(
        detail.mapping && Object.keys(detail.mapping).length > 0
          ? detail.mapping
          : detail.suggested_mapping || {}
      );
      setDefaultDomain(detail.validation?.inferred_domain || "");
    } catch {
      setError("That upload could not be loaded.");
    }
  }, []);

  const submitUpload = async event => {
    event.preventDefault();
    if (!file) {
      setError("Choose a CSV file first.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const response = await api.post("/intake/uploads", formData);
      setSelected(response.data);
      setMapping(response.data.suggested_mapping || {});
      setDefaultDomain(response.data.validation?.inferred_domain || "");
      setFile(null);
      setNotice("Upload accepted. Review the mapping and validation report before processing.");
      loadUploads();
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      if (typeof detail === "string") {
        setError(detail);
      } else if (detail && typeof detail === "object") {
        const messages = detail.file_errors || detail.missing_required_fields || [];
        setError(messages.length ? messages.join(" ") : "Upload failed validation.");
      } else {
        setError("Upload failed validation.");
      }
    } finally {
      setBusy(false);
    }
  };

  const updateMapping = (key, value) => {
    setMapping(current => {
      const next = { ...current };
      if (value) next[key] = value;
      else delete next[key];
      return next;
    });
  };

  const missingRequired = fields.filter(field => field.required && !mapping[field.key]);

  const processUpload = async () => {
    if (!selected) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await api.post(`/intake/uploads/${selected.upload_id}/process`, {
        mapping,
        default_domain: defaultDomain || null,
      });
      setSelected(response.data);
      setNotice("Processing started. Status refreshes automatically.");
      loadUploads();
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      if (detail && typeof detail === "object") {
        setSelected(current => current ? { ...current, status: "validation_failed", validation: detail } : current);
        setError("The mapping did not pass validation. Review the report below.");
      } else {
        setError(typeof detail === "string" ? detail : "Processing could not be started.");
      }
    } finally {
      setBusy(false);
    }
  };

  const processable = selected && ["awaiting_mapping", "validation_failed"].includes(selected.status);

  return (
    <div style={{ display: "grid", gap: 18 }}>
      <header>
        <h1 style={{ color: "white", fontSize: 22, marginBottom: 5 }}>New patient intake</h1>
        <p style={{ color: "#94a3b8", fontSize: 13, margin: 0 }}>
          Upload a CSV, map its columns to project fields, and process it in an isolated workspace. Uploaded records are
          never merged into the baseline dataset, conflict queue, or model artifacts.
        </p>
      </header>

      {error && (
        <div role="alert" style={{ ...PANEL, color: "#fca5a5", fontSize: 13, borderColor: "rgba(239,68,68,0.35)" }}>
          {error}
        </div>
      )}
      {notice && (
        <div role="status" style={{ ...PANEL, color: "#6ee7b7", fontSize: 13, borderColor: "rgba(16,185,129,0.3)" }}>
          {notice}
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.8fr) minmax(260px, 0.8fr)", gap: 18 }}>
        <div style={{ display: "grid", gap: 18, minWidth: 0 }}>
          {canUpload ? (
            <form onSubmit={submitUpload} style={{ ...PANEL, display: "grid", gap: 12 }}>
              <div>
                <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>1. Upload CSV</h2>
                <p style={{ color: "#64748b", fontSize: 12, margin: "5px 0 0" }}>
                  CSV only, up to 20,000 rows and 5 MB. Required fields are patient ID, name, district, village, and cadre.
                </p>
              </div>
              <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  onChange={event => setFile(event.target.files?.[0] || null)}
                  style={{ ...INPUT, padding: 8, color: "#cbd5e1" }}
                />
                <button type="submit" disabled={busy || !file} style={{
                  background: busy || !file ? "#1e293b" : "#2563eb",
                  color: busy || !file ? "#64748b" : "white",
                  border: "none",
                  borderRadius: 8,
                  padding: "10px 16px",
                  cursor: busy || !file ? "not-allowed" : "pointer",
                  fontSize: 13,
                  fontWeight: 600,
                }}>
                  {busy ? "Uploading…" : "Upload and validate"}
                </button>
              </div>
            </form>
          ) : (
            <div style={{ ...PANEL, color: "#94a3b8", fontSize: 13 }}>
              Your role can review intake uploads but cannot create or process them.
            </div>
          )}

          {selected && (
            <>
              <section style={{ ...PANEL, display: "grid", gap: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                  <div>
                    <h2 style={{ color: "white", fontSize: 16, margin: 0 }}>{selected.original_filename}</h2>
                    <p style={{ color: "#64748b", fontSize: 12, margin: "4px 0 0" }}>
                      {selected.upload_id} · {formatDateTime(selected.created_at)} · {selected.created_by}
                    </p>
                  </div>
                  <StatusBadge status={selected.status} />
                </div>
                <div style={{ display: "flex", gap: 18, flexWrap: "wrap", color: "#94a3b8", fontSize: 12 }}>
                  <span>Rows: <strong style={{ color: "white" }}>{(selected.row_count || 0).toLocaleString()}</strong></span>
                  <span>Step: <strong style={{ color: "white" }}>{selected.step || "—"}</strong></span>
                  <span>Columns: <strong style={{ color: "white" }}>{(selected.columns || []).length}</strong></span>
                </div>
                {selected.error_message && (
                  <div style={{ color: "#fca5a5", fontSize: 12 }}>{selected.error_message}</div>
                )}
              </section>

              <ValidationReport validation={selected.validation} />

              {processable && canUpload && (
                <>
                  <MappingEditor
                    fields={fields}
                    columns={selected.columns || []}
                    mapping={mapping}
                    onChange={updateMapping}
                    defaultDomain={defaultDomain}
                    setDefaultDomain={setDefaultDomain}
                  />
                  <section style={{ ...PANEL, display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
                    <div style={{ color: missingRequired.length ? "#fca5a5" : "#94a3b8", fontSize: 12 }}>
                      {missingRequired.length
                        ? `Map these required fields first: ${missingRequired.map(field => field.key).join(", ")}`
                        : "Required fields are mapped. Processing uses a separate workspace."}
                    </div>
                    <button
                      type="button"
                      onClick={processUpload}
                      disabled={busy || missingRequired.length > 0}
                      style={{
                        background: busy || missingRequired.length > 0 ? "#1e293b" : "#059669",
                        color: busy || missingRequired.length > 0 ? "#64748b" : "white",
                        border: "none",
                        borderRadius: 8,
                        padding: "10px 18px",
                        cursor: busy || missingRequired.length > 0 ? "not-allowed" : "pointer",
                        fontSize: 13,
                        fontWeight: 600,
                      }}
                    >
                      {busy ? "Starting…" : "Validate and process"}
                    </button>
                  </section>
                </>
              )}

              {selected.status === "completed" && <Results upload={selected} />}

              {selected.steps?.length > 0 && (
                <section style={{ ...PANEL, display: "grid", gap: 8 }}>
                  <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>Processing log</h2>
                  {selected.steps.map((step, index) => (
                    <div key={`${step.step}-${index}`} style={{ color: "#94a3b8", fontSize: 12 }}>
                      <strong style={{ color: step.returncode === 0 ? "#6ee7b7" : "#fca5a5" }}>{step.step}</strong>
                      {` · ${step.seconds}s · exit ${step.returncode}`}
                    </div>
                  ))}
                </section>
              )}
            </>
          )}

          {!selected && (
            <div style={{ ...PANEL, color: "#64748b", fontSize: 13 }}>
              Upload a CSV or select a recent upload to see its validation report, mapping, status, and results.
            </div>
          )}
        </div>

        <aside style={{ display: "grid", gap: 10, alignContent: "start" }}>
          <h2 style={{ color: "white", fontSize: 14, margin: "0 0 2px" }}>Recent uploads</h2>
          {uploads.length === 0 && (
            <div style={{ ...PANEL, color: "#64748b", fontSize: 12 }}>No intake uploads yet.</div>
          )}
          {uploads.map(upload => (
            <button
              key={upload.upload_id}
              type="button"
              onClick={() => selectUpload(upload)}
              style={{
                ...PANEL,
                padding: 14,
                textAlign: "left",
                cursor: "pointer",
                borderColor: selected?.upload_id === upload.upload_id ? "rgba(96,165,250,0.5)" : "rgba(255,255,255,0.07)",
                background: selected?.upload_id === upload.upload_id ? "rgba(37,99,235,0.1)" : "#0f1623",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
                <strong style={{ color: "#e2e8f0", fontSize: 12, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {upload.original_filename}
                </strong>
                <StatusBadge status={upload.status} />
              </div>
              <div style={{ color: "#64748b", fontSize: 11, marginTop: 6 }}>
                {(upload.row_count || 0).toLocaleString()} rows · {formatDateTime(upload.created_at)}
              </div>
            </button>
          ))}
        </aside>
      </div>
    </div>
  );
}
