export function validateFollowUpTask(form) {
  const errors = [];
  if (!String(form.patient_id || "").trim()) {
    errors.push("Patient ID is required.");
  }
  if (!String(form.assigned_to || "").trim()) {
    errors.push("Select an assignee.");
  }
  if (!String(form.due_date || "").trim()) {
    errors.push("Due date is required.");
  }
  const reason = String(form.reason || "").trim();
  if (reason.length < 3) {
    errors.push("Reason must be at least 3 characters.");
  }
  if (reason.length > 500) {
    errors.push("Reason must be 500 characters or fewer.");
  }
  const notes = String(form.notes || "");
  if (notes.length > 2000) {
    errors.push("Notes must be 2,000 characters or fewer.");
  }
  return errors;
}

export function buildCreateTaskPayload(form) {
  return {
    ...form,
    patient_id: String(form.patient_id || "").trim(),
    domain: form.domain || null,
    assigned_to: String(form.assigned_to || "").trim(),
    due_date: String(form.due_date || "").trim(),
    reason: String(form.reason || "").trim(),
    notes: String(form.notes || ""),
  };
}

export function apiErrorMessage(detail, fallback) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map(item => item?.msg || item?.message || "")
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  if (detail && typeof detail === "object" && typeof detail.message === "string") {
    return detail.message;
  }
  return fallback;
}
