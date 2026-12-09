import React, { useCallback, useEffect, useMemo, useState } from "react";
import api from "../api/client";
import { formatDate, formatDateTime } from "../utils/formatDate";
import {
  apiErrorMessage,
  buildCreateTaskPayload,
  validateFollowUpTask,
} from "../utils/followUpForm";

const PANEL = {
  background: "#0f1623",
  border: "1px solid rgba(255,255,255,0.07)",
  borderRadius: 12,
  padding: 18,
};

const INPUT = {
  background: "rgba(255,255,255,0.04)",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 8,
  padding: "9px 11px",
  color: "#e2e8f0",
  fontSize: 12,
  outline: "none",
};

const STATUS_LABELS = {
  open: "Open",
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

const STATUS_COLORS = {
  open: { color: "#93c5fd", background: "rgba(59,130,246,0.12)", border: "rgba(59,130,246,0.25)" },
  in_progress: { color: "#fcd34d", background: "rgba(245,158,11,0.12)", border: "rgba(245,158,11,0.25)" },
  completed: { color: "#6ee7b7", background: "rgba(16,185,129,0.12)", border: "rgba(16,185,129,0.25)" },
  cancelled: { color: "#cbd5e1", background: "rgba(148,163,184,0.12)", border: "rgba(148,163,184,0.25)" },
};

function StatusBadge({ status }) {
  const style = STATUS_COLORS[status] || STATUS_COLORS.open;
  return (
    <span style={{
      color: style.color,
      background: style.background,
      border: `1px solid ${style.border}`,
      borderRadius: 20,
      padding: "3px 8px",
      fontSize: 10,
      fontWeight: 700,
      whiteSpace: "nowrap",
    }}>
      {STATUS_LABELS[status] || status}
    </span>
  );
}

function Metric({ label, value, note, danger }) {
  return (
    <article style={{ ...PANEL, padding: 14 }}>
      <p style={{ color: "#94a3b8", fontSize: 10, letterSpacing: 1, margin: 0 }}>{label}</p>
      <strong style={{ display: "block", color: danger ? "#fca5a5" : "white", fontSize: 24, margin: "6px 0 2px" }}>
        {value}
      </strong>
      {note && <p style={{ color: "#64748b", fontSize: 10, margin: 0 }}>{note}</p>}
    </article>
  );
}

export function TaskForm({ assignees, onCreate, busy, assigneesLoading = false, assigneesError = "" }) {
  const [form, setForm] = useState({
    patient_id: "",
    domain: "",
    assigned_to: "",
    due_date: "",
    priority: "routine",
    reason: "",
    notes: "",
  });
  const [validationErrors, setValidationErrors] = useState([]);

  const update = (key, value) => {
    setValidationErrors([]);
    setForm(current => ({ ...current, [key]: value }));
  };

  const submit = async event => {
    event.preventDefault();
    // Read the submitted DOM values as well as React state so a missed change
    // event cannot clear a selected assignee and produce a false validation error.
    const data = new FormData(event.currentTarget);
    const submitted = {
      patient_id: String(data.get("patient_id") || ""),
      domain: String(data.get("domain") || ""),
      assigned_to: String(data.get("assigned_to") || ""),
      due_date: String(data.get("due_date") || ""),
      priority: String(data.get("priority") || "routine"),
      reason: String(data.get("reason") || ""),
      notes: String(data.get("notes") || ""),
    };
    setForm(submitted);
    const errors = validateFollowUpTask(submitted);
    if (errors.length > 0) {
      setValidationErrors(errors);
      return;
    }
    setValidationErrors([]);
    const result = await onCreate(buildCreateTaskPayload(submitted));
    if (result && result.ok === false) {
      setValidationErrors([result.message || "Task could not be created."]);
    }
  };

  return (
    <form
      onSubmit={submit}
      noValidate
      style={{ ...PANEL, display: "grid", gap: 10 }}
    >
      <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>Create follow-up task</h2>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 8 }}>
        <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
          Patient ID
          <input name="patient_id" style={INPUT} value={form.patient_id} onChange={event => update("patient_id", event.target.value)} required />
        </label>
        <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
          Domain (optional)
          <select name="domain" style={INPUT} value={form.domain} onChange={event => update("domain", event.target.value)}>
            <option value="">From patient record</option>
            <option value="maternal">Maternal</option>
            <option value="child">Child</option>
            <option value="chronic">Chronic</option>
          </select>
        </label>
        <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
          Assignee
          <select name="assigned_to" style={INPUT} value={form.assigned_to} onChange={event => update("assigned_to", event.target.value)} required>
            <option value="">{assigneesLoading ? "Loading assignees…" : "Select a user"}</option>
            {assignees.map(user => (
              <option key={user.email} value={user.email}>{user.name} · {user.role}</option>
            ))}
          </select>
          {assigneesError && <span role="alert" style={{ color: "#fca5a5", fontSize: 10 }}>{assigneesError}</span>}
          {!assigneesLoading && !assigneesError && assignees.length === 0 && (
            <span role="alert" style={{ color: "#fcd34d", fontSize: 10 }}>
              No eligible assignees were found. Ensure an admin, clinician, or CHW account exists.
            </span>
          )}
        </label>
        <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
          Due date
          <input name="due_date" type="date" style={INPUT} value={form.due_date} onChange={event => update("due_date", event.target.value)} required />
        </label>
        <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
          Priority
          <select name="priority" style={INPUT} value={form.priority} onChange={event => update("priority", event.target.value)}>
            <option value="routine">Routine</option>
            <option value="soon">Soon</option>
            <option value="urgent">Urgent</option>
          </select>
        </label>
      </div>
      <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
        Reason
        <input name="reason" style={INPUT} value={form.reason} onChange={event => update("reason", event.target.value)} minLength={3} maxLength={500} required />
      </label>
      <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
        Notes (optional)
        <textarea name="notes" style={{ ...INPUT, minHeight: 60 }} value={form.notes} maxLength={2000} onChange={event => update("notes", event.target.value)} />
      </label>
      {validationErrors.length > 0 && (
        <div role="alert" style={{
          color: "#fca5a5",
          background: "rgba(239,68,68,0.08)",
          border: "1px solid rgba(239,68,68,0.25)",
          borderRadius: 8,
          padding: "8px 10px",
          fontSize: 11,
        }}>
          {validationErrors.map(error => <div key={error}>{error}</div>)}
        </div>
      )}
      <button type="submit" disabled={busy} style={{
        justifySelf: "start",
        background: busy ? "#1e293b" : "#2563eb",
        color: busy ? "#64748b" : "white",
        border: "none",
        borderRadius: 8,
        padding: "9px 14px",
        cursor: busy ? "not-allowed" : "pointer",
        fontSize: 12,
        fontWeight: 600,
      }}>
        {busy ? "Creating…" : "Create task"}
      </button>
    </form>
  );
}

export default function FollowUpsPage({ user }) {
  const [tasks, setTasks] = useState([]);
  const [total, setTotal] = useState(0);
  const [summary, setSummary] = useState({});
  const [assignees, setAssignees] = useState([]);
  const [assigneesLoading, setAssigneesLoading] = useState(false);
  const [assigneesError, setAssigneesError] = useState("");
  const [filters, setFilters] = useState({ status: "", assigned_to: "", overdue: false });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const canManage = ["admin", "clinician"].includes(user.role);
  const canWrite = ["admin", "clinician", "chw"].includes(user.role);
  const LIMIT = 25;

  const loadTasks = useCallback(async () => {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.assigned_to && canManage) params.set("assigned_to", filters.assigned_to);
    if (filters.overdue) params.set("overdue", "true");
    params.set("page", page);
    params.set("limit", LIMIT);
    try {
      const response = await api.get(`/follow-ups/?${params.toString()}`);
      setTasks(response.data.records || []);
      setTotal(response.data.total || 0);
      setError("");
    } catch {
      setError("Follow-up tasks could not be loaded.");
    }
  }, [filters.status, filters.assigned_to, filters.overdue, page, canManage]);

  const loadSummary = useCallback(async () => {
    try {
      const response = await api.get("/follow-ups/summary");
      setSummary(response.data || {});
    } catch {
      // The list error is enough; summary failure should not hide tasks.
    }
  }, []);

  useEffect(() => {
    loadTasks();
    loadSummary();
  }, [loadTasks, loadSummary]);

  useEffect(() => {
    if (!canManage) return;
    setAssigneesLoading(true);
    setAssigneesError("");
    api.get("/follow-ups/assignees")
      .then(response => setAssignees(response.data.assignees || []))
      .catch(() => {
        setAssignees([]);
        setAssigneesError("Eligible assignees could not be loaded. Check the API connection and try reloading.");
      })
      .finally(() => setAssigneesLoading(false));
  }, [canManage]);

  const selectTask = async task => {
    setError("");
    setNotice("");
    setNote("");
    try {
      const response = await api.get(`/follow-ups/${task.task_id}`);
      setSelected(response.data);
    } catch {
      setError("Task details could not be loaded.");
    }
  };

  const createTask = async form => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await api.post("/follow-ups/", form);
      setSelected(response.data);
      setNotice("Follow-up task created.");
      await loadTasks();
      await loadSummary();
      return { ok: true };
    } catch (requestError) {
      const message = apiErrorMessage(
        requestError.response?.data?.detail,
        "Task could not be created.",
      );
      setError(message);
      return { ok: false, message };
    } finally {
      setBusy(false);
    }
  };

  const changeStatus = async status => {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      const response = await api.patch(`/follow-ups/${selected.task_id}`, {
        version: selected.version,
        status,
      });
      setSelected(response.data);
      setNotice(`Status changed to ${STATUS_LABELS[status] || status}.`);
      await loadTasks();
      await loadSummary();
    } catch (requestError) {
      setError(apiErrorMessage(requestError.response?.data?.detail, "Task could not be updated."));
    } finally {
      setBusy(false);
    }
  };

  const saveEdits = async event => {
    event.preventDefault();
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      const response = await api.patch(`/follow-ups/${selected.task_id}`, {
        version: selected.version,
        assigned_to: selected.assigned_to,
        due_date: selected.due_date,
        priority: selected.priority,
        reason: selected.reason,
        notes: selected.notes || "",
      });
      setSelected(response.data);
      setNotice("Task updated.");
      await loadTasks();
      await loadSummary();
    } catch (requestError) {
      setError(apiErrorMessage(requestError.response?.data?.detail, "Task could not be updated."));
    } finally {
      setBusy(false);
    }
  };

  const addNote = async event => {
    event.preventDefault();
    if (!selected || !note.trim()) return;
    setBusy(true);
    setError("");
    try {
      const response = await api.post(`/follow-ups/${selected.task_id}/notes`, {
        version: selected.version,
        note: note.trim(),
      });
      setSelected(response.data.task);
      setNote("");
      setNotice("Note added.");
      await loadSummary();
    } catch (requestError) {
      setError(apiErrorMessage(requestError.response?.data?.detail, "Note could not be added."));
    } finally {
      setBusy(false);
    }
  };

  const updateSelected = (key, value) => {
    setSelected(current => current ? { ...current, [key]: value } : current);
  };

  const totalPages = Math.max(1, Math.ceil(total / LIMIT));
  const statusActions = useMemo(() => {
    if (!selected || !canWrite) return [];
    if (selected.status === "open") return [["in_progress", "Start"], ["cancelled", "Cancel"]];
    if (selected.status === "in_progress") return [["completed", "Complete"], ["cancelled", "Cancel"]];
    return [];
  }, [selected, canWrite]);

  return (
    <div style={{ display: "grid", gap: 18 }}>
      <header>
        <h1 style={{ color: "white", fontSize: 22, marginBottom: 5 }}>Patient follow-ups</h1>
        <p style={{ color: "#94a3b8", fontSize: 13, margin: 0 }}>
          Persistent follow-up tasks with append-only status history. Completed and cancelled tasks are terminal; create a new task for further follow-up.
        </p>
      </header>

      {error && <div role="alert" style={{ ...PANEL, color: "#fca5a5", borderColor: "rgba(239,68,68,0.35)" }}>{error}</div>}
      {notice && <div role="status" style={{ ...PANEL, color: "#6ee7b7", borderColor: "rgba(16,185,129,0.3)" }}>{notice}</div>}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
        <Metric label="OPEN" value={(summary.open || 0).toLocaleString()} note="Awaiting start" />
        <Metric label="IN PROGRESS" value={(summary.in_progress || 0).toLocaleString()} note="Active follow-up" />
        <Metric label="OVERDUE" value={(summary.overdue || 0).toLocaleString()} note="Past due and still active" danger />
        <Metric label="COMPLETED" value={(summary.completed || 0).toLocaleString()} note="Terminal tasks" />
      </div>

      {canManage && (
        <TaskForm
          key="create-task-form"
          assignees={assignees}
          onCreate={createTask}
          busy={busy}
          assigneesLoading={assigneesLoading}
          assigneesError={assigneesError}
        />
      )}

      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.5fr) minmax(320px, 0.9fr)", gap: 18 }}>
        <section style={{ display: "grid", gap: 10, minWidth: 0 }}>
          <div style={{ ...PANEL, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <select style={INPUT} value={filters.status} onChange={event => { setFilters(current => ({ ...current, status: event.target.value })); setPage(1); }}>
              <option value="">All statuses</option>
              {Object.entries(STATUS_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            {canManage && (
              <select style={INPUT} value={filters.assigned_to} onChange={event => { setFilters(current => ({ ...current, assigned_to: event.target.value })); setPage(1); }}>
                <option value="">All assignees</option>
                {assignees.map(item => <option key={item.email} value={item.email}>{item.name}</option>)}
              </select>
            )}
            <label style={{ display: "flex", gap: 6, alignItems: "center", color: "#94a3b8", fontSize: 12 }}>
              <input type="checkbox" checked={filters.overdue} onChange={event => { setFilters(current => ({ ...current, overdue: event.target.checked })); setPage(1); }} />
              Overdue only
            </label>
            <span style={{ color: "#64748b", fontSize: 11, marginLeft: "auto" }}>{total.toLocaleString()} tasks</span>
          </div>

          <div style={{ overflowX: "auto", border: "1px solid rgba(255,255,255,0.07)", borderRadius: 10 }}>
            <table style={{ width: "100%", borderCollapse: "collapse", color: "#cbd5e1", fontSize: 12, minWidth: 720 }}>
              <thead>
                <tr style={{ textAlign: "left", color: "#94a3b8" }}>
                  <th scope="col" style={{ padding: 10 }}>Patient</th>
                  <th scope="col" style={{ padding: 10 }}>Domain</th>
                  <th scope="col" style={{ padding: 10 }}>Assignee</th>
                  <th scope="col" style={{ padding: 10 }}>Due</th>
                  <th scope="col" style={{ padding: 10 }}>Priority</th>
                  <th scope="col" style={{ padding: 10 }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map(task => (
                  <tr
                    key={task.task_id}
                    onClick={() => selectTask(task)}
                    style={{ borderTop: "1px solid rgba(255,255,255,0.06)", cursor: "pointer" }}
                  >
                    <td style={{ padding: 10 }}>
                      <strong style={{ color: "#e2e8f0" }}>{task.patient_name || task.patient_id}</strong>
                      <span style={{ display: "block", color: "#64748b", fontSize: 10 }}>{task.patient_id} · {task.district || "—"}</span>
                    </td>
                    <td style={{ padding: 10 }}>{task.domain}</td>
                    <td style={{ padding: 10 }}>{task.assigned_to}</td>
                    <td style={{ padding: 10, color: task.overdue ? "#fca5a5" : "#cbd5e1" }}>
                      {formatDate(task.due_date)}{task.overdue ? " · overdue" : ""}
                    </td>
                    <td style={{ padding: 10 }}>{task.priority}</td>
                    <td style={{ padding: 10 }}><StatusBadge status={task.status} /></td>
                  </tr>
                ))}
                {tasks.length === 0 && (
                  <tr><td colSpan={6} style={{ padding: 18, color: "#64748b" }}>No follow-up tasks match these filters.</td></tr>
                )}
              </tbody>
            </table>
          </div>

          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", alignItems: "center" }}>
            <button type="button" disabled={page <= 1} onClick={() => setPage(current => current - 1)} style={{ ...INPUT, cursor: page <= 1 ? "not-allowed" : "pointer" }}>Previous</button>
            <span style={{ color: "#94a3b8", fontSize: 12 }}>Page {page} of {totalPages}</span>
            <button type="button" disabled={page >= totalPages} onClick={() => setPage(current => current + 1)} style={{ ...INPUT, cursor: page >= totalPages ? "not-allowed" : "pointer" }}>Next</button>
          </div>
        </section>

        <aside style={{ display: "grid", gap: 10, alignContent: "start" }}>
          {!selected && <div style={{ ...PANEL, color: "#64748b", fontSize: 12 }}>Select a task to view details, change status, and add notes.</div>}
          {selected && (
            <>
              <section style={{ ...PANEL, display: "grid", gap: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "start" }}>
                  <div>
                    <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>{selected.patient_name || selected.patient_id}</h2>
                    <p style={{ color: "#64748b", fontSize: 11, margin: "4px 0 0" }}>
                      {selected.patient_id} · {selected.domain} · version {selected.version}
                    </p>
                  </div>
                  <StatusBadge status={selected.status} />
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {statusActions.map(([status, label]) => (
                    <button
                      key={status}
                      type="button"
                      disabled={busy}
                      onClick={() => changeStatus(status)}
                      style={{
                        background: status === "cancelled" ? "rgba(239,68,68,0.12)" : "#059669",
                        color: status === "cancelled" ? "#fca5a5" : "white",
                        border: "none",
                        borderRadius: 7,
                        padding: "7px 10px",
                        cursor: busy ? "not-allowed" : "pointer",
                        fontSize: 11,
                        fontWeight: 600,
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                <form onSubmit={saveEdits} style={{ display: "grid", gap: 8 }}>
                  <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
                    Assignee
                    <select
                      style={INPUT}
                      value={selected.assigned_to}
                      onChange={event => updateSelected("assigned_to", event.target.value)}
                      disabled={!canManage || selected.status === "completed" || selected.status === "cancelled"}
                    >
                      {!assignees.some(item => item.email === selected.assigned_to) && <option value={selected.assigned_to}>{selected.assigned_to}</option>}
                      {assignees.map(item => <option key={item.email} value={item.email}>{item.name} · {item.role}</option>)}
                    </select>
                  </label>
                  <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
                    Due date
                    <input type="date" style={INPUT} value={selected.due_date || ""} onChange={event => updateSelected("due_date", event.target.value)} disabled={!canManage || selected.status === "completed" || selected.status === "cancelled"} />
                  </label>
                  <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
                    Priority
                    <select style={INPUT} value={selected.priority} onChange={event => updateSelected("priority", event.target.value)} disabled={!canManage || selected.status === "completed" || selected.status === "cancelled"}>
                      <option value="routine">Routine</option>
                      <option value="soon">Soon</option>
                      <option value="urgent">Urgent</option>
                    </select>
                  </label>
                  <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
                    Reason
                    <input style={INPUT} value={selected.reason || ""} onChange={event => updateSelected("reason", event.target.value)} disabled={!canManage || selected.status === "completed" || selected.status === "cancelled"} maxLength={500} />
                  </label>
                  <label style={{ display: "grid", gap: 4, color: "#94a3b8", fontSize: 11 }}>
                    Notes
                    <textarea style={{ ...INPUT, minHeight: 56 }} value={selected.notes || ""} onChange={event => updateSelected("notes", event.target.value)} disabled={!canWrite || selected.status === "completed" || selected.status === "cancelled"} maxLength={2000} />
                  </label>
                  {canManage && selected.status !== "completed" && selected.status !== "cancelled" && (
                    <button type="submit" disabled={busy} style={{ justifySelf: "start", background: "#2563eb", color: "white", border: "none", borderRadius: 7, padding: "7px 10px", cursor: busy ? "not-allowed" : "pointer", fontSize: 11, fontWeight: 600 }}>
                      Save changes
                    </button>
                  )}
                </form>
              </section>

              <section style={{ ...PANEL, display: "grid", gap: 8 }}>
                <h3 style={{ color: "white", fontSize: 13, margin: 0 }}>Event history</h3>
                {(selected.events || []).map(event => (
                  <div key={event.event_id} style={{ color: "#94a3b8", fontSize: 11, borderTop: "1px solid rgba(255,255,255,0.05)", paddingTop: 6 }}>
                    <strong style={{ color: "#cbd5e1" }}>{event.event_type.replaceAll("_", " ")}</strong>
                    {` · ${event.actor_email} · ${formatDateTime(event.created_at)}`}
                    {event.from_status && ` · ${event.from_status} → ${event.to_status}`}
                    {event.notes && <div style={{ color: "#93c5fd", marginTop: 3 }}>{event.notes}</div>}
                  </div>
                ))}
                {canWrite && selected.status !== "completed" && selected.status !== "cancelled" && (
                  <form onSubmit={addNote} style={{ display: "grid", gap: 6, marginTop: 4 }}>
                    <textarea style={{ ...INPUT, minHeight: 54 }} value={note} onChange={event => setNote(event.target.value)} maxLength={2000} placeholder="Add a note" />
                    <button type="submit" disabled={busy || !note.trim()} style={{ justifySelf: "start", background: "#0f766e", color: "white", border: "none", borderRadius: 7, padding: "7px 10px", cursor: busy || !note.trim() ? "not-allowed" : "pointer", fontSize: 11, fontWeight: 600 }}>
                      Add note
                    </button>
                  </form>
                )}
              </section>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
