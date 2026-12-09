import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import api from "../api/client";
import FollowUpsPage from "./FollowUpsPage";

jest.mock("../api/client", () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    patch: jest.fn(),
  },
}));

const assignees = [{ email: "admin@example.gov", name: "System Administrator", role: "admin" }];

function setNativeValue(element, value) {
  const prototype = Object.getPrototypeOf(element);
  const setter = Object.getOwnPropertyDescriptor(prototype, "value").set;
  setter.call(element, value);
  element.dispatchEvent(new Event("input", { bubbles: true }));
  element.dispatchEvent(new Event("change", { bubbles: true }));
}

async function renderPage() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(<FollowUpsPage user={{ email: "admin@example.gov", role: "admin", name: "Admin" }} />);
  });
  return { container, root };
}

beforeEach(() => {
  jest.clearAllMocks();
  global.IS_REACT_ACT_ENVIRONMENT = true;
  api.get.mockImplementation(url => {
    if (url.includes("assignees")) return Promise.resolve({ data: { assignees } });
    if (url.includes("summary")) return Promise.resolve({ data: { open: 1 } });
    return Promise.resolve({ data: { records: [], total: 0 } });
  });
  api.post.mockResolvedValue({
    data: {
      task_id: "task-1",
      patient_id: "W00001",
      assigned_to: "admin@example.gov",
      status: "open",
      version: 1,
      events: [],
    },
  });
});

test("the create form keeps its selected assignee after a failed submit", async () => {
  api.post.mockRejectedValueOnce({
    response: { data: { detail: "Assigned user was not found" } },
  });
  const { container, root } = await renderPage();
  const form = container.querySelector("form");
  const assignee = [...form.querySelectorAll("select")]
    .find(element => [...element.options].some(option => option.value === "admin@example.gov"));
  const inputs = [...form.querySelectorAll("input")];
  const button = [...form.querySelectorAll("button")]
    .find(element => element.textContent.includes("Create task"));

  act(() => {
    setNativeValue(assignee, "admin@example.gov");
    setNativeValue(inputs[0], "W00001");
    setNativeValue(inputs[1], "2026-12-15");
    setNativeValue(inputs[2], "Synthetic follow-up");
  });
  await act(async () => {
    button.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });

  expect(container.querySelector('[role="alert"]').textContent).toContain("Assigned user was not found");
  expect(assignee.value).toBe("admin@example.gov");
  expect(form.textContent).not.toContain("Select an assignee.");

  act(() => root.unmount());
  container.remove();
});

test("submit reads the selected assignee from the form even if React missed the change event", async () => {
  const { container, root } = await renderPage();
  const form = container.querySelector("form");
  const assignee = [...form.querySelectorAll("select")]
    .find(element => [...element.options].some(option => option.value === "admin@example.gov"));
  const inputs = [...form.querySelectorAll("input")];
  const button = [...form.querySelectorAll("button")]
    .find(element => element.textContent.includes("Create task"));

  act(() => {
    assignee.value = "admin@example.gov";
    inputs[0].value = "W00001";
    inputs[1].value = "2026-12-15";
    inputs[2].value = "Synthetic follow-up";
  });

  await act(async () => {
    button.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });

  expect(api.post).toHaveBeenCalledWith("/follow-ups/", expect.objectContaining({
    assigned_to: "admin@example.gov",
  }));
  expect(assignee.value).toBe("admin@example.gov");
  expect(form.textContent).not.toContain("Select an assignee.");

  act(() => root.unmount());
  container.remove();
});

test("the create form keeps its selected assignee after a successful submit", async () => {
  const { container, root } = await renderPage();
  const form = container.querySelector("form");
  const assignee = [...form.querySelectorAll("select")]
    .find(element => [...element.options].some(option => option.value === "admin@example.gov"));
  const inputs = [...form.querySelectorAll("input")];
  const button = [...form.querySelectorAll("button")]
    .find(element => element.textContent.includes("Create task"));

  act(() => {
    setNativeValue(assignee, "admin@example.gov");
    setNativeValue(inputs[0], "W00001");
    setNativeValue(inputs[1], "2026-12-15");
    setNativeValue(inputs[2], "Synthetic follow-up");
  });
  expect(assignee.value).toBe("admin@example.gov");
  expect(form.textContent).not.toContain("Select an assignee.");

  await act(async () => {
    button.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });

  expect(api.post).toHaveBeenCalledWith("/follow-ups/", expect.objectContaining({
    assigned_to: "admin@example.gov",
  }));
  expect(container.querySelector('[role="status"]').textContent).toContain("Follow-up task created.");
  expect(assignee.value).toBe("admin@example.gov");
  expect(form.textContent).not.toContain("Select an assignee.");

  act(() => root.unmount());
  container.remove();
});
