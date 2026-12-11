import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { TaskForm } from "../pages/FollowUpsPage";
import {
  apiErrorMessage,
  buildCreateTaskPayload,
  validateFollowUpTask,
} from "./followUpForm";

const validForm = {
  patient_id: "W00001",
  domain: "",
  assigned_to: "admin@example.gov",
  due_date: "2026-12-15",
  priority: "routine",
  reason: "Synthetic follow-up",
  notes: "",
};

test("a valid form has no validation errors", () => {
  expect(validateFollowUpTask(validForm)).toEqual([]);
});

test("missing assignee is reported instead of silently disabling submit", () => {
  const errors = validateFollowUpTask({ ...validForm, assigned_to: "" });
  expect(errors).toContain("Select an assignee.");
});

test("required fields and reason length are reported together", () => {
  const errors = validateFollowUpTask({
    ...validForm,
    patient_id: " ",
    due_date: "",
    reason: "no",
  });
  expect(errors).toContain("Patient ID is required.");
  expect(errors).toContain("Due date is required.");
  expect(errors).toContain("Reason must be at least 3 characters.");
});

test("the create payload preserves the form and normalizes empty optional values", () => {
  expect(buildCreateTaskPayload(validForm)).toEqual({
    ...validForm,
    patient_id: "W00001",
    domain: null,
    assigned_to: "admin@example.gov",
    due_date: "2026-12-15",
    reason: "Synthetic follow-up",
    notes: "",
  });
});

test("API detail arrays are converted to a readable message", () => {
  expect(apiErrorMessage([{ msg: "value is not a valid date" }], "fallback"))
    .toBe("value is not a valid date");
});

test("Create task stays clickable when no assignee is selected so validation can explain it", () => {
  const html = renderToStaticMarkup(
    <TaskForm assignees={[]} onCreate={() => Promise.resolve({ ok: true })} busy={false} />
  );
  expect(html).toContain("Create task");
  expect(html).not.toMatch(/<button[^>]*disabled[^>]*>Create task<\/button>/);
  expect(html).toContain("No eligible assignees were found");
});

