// Phase 9c, S4 (PLAN_PHASE9C_BUILD.md section 3; N3116; TR-08, TR-11, TR-12, BD-13): the shell of the three new
// views. "How this score is calculated" for everyone who sees People, "Simulations" for the managers - both with an
// organisation open - and "AI provider" for the super administrator alone, with no organisation open as with one (as
// To review); each a stub its area builds (A1: their accessibility is Phase 10's), with its address and its icon. A
// person's drawer has `onCalculation(personId)`: it closes the drawer and shows the calculation for that person - a
// dialog's open puts back any change of the address, so the console makes the move. And api.js exports the helpers
// the area modules build their calls from. Only fetch is replaced - and here the drawer, by a stand-in whose one
// button calls the prop C4's link will call.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import * as api from "./api.js";
import { fakeServer, sections, signIn } from "./test/server.js";
import { MODEL, MODEL_READ, calculated, noExplanation } from "./test/explanation.js";
import { GET as AI_STATUS_READ, STATUS as AI_STATUS } from "./test/aiProvider.js";
import {
  CONTEXT, CONTEXT_READ, MESSAGES, MESSAGES_READ, RUNS_READ, RUN_READ, SENT, TRACE_READ, row, trace,
} from "./test/simRuns.js";

vi.mock("./components/EmployeeDrawer.jsx", async () => {
  const { createElement: h } = await import("react");
  return {
    default: ({ employeeId, name, onCalculation }) => h("div", { role: "dialog", "aria-label": name },
      h("button", { type: "button", onClick: () => onCalculation(employeeId) }, "How it is calculated")),
  };
});

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const READS = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map((p) => [`GET ${D}/${p}`,
  NOT_HERE]));
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20, campaigns_scored: 2 };
const ORGS = [{ id: "t1", name: "Contoso", created_at: "2026-11-01T09:00:00Z", users: 3, invited: 0, employees: 1 }];
const h1 = () => screen.getByRole("heading", { level: 1 });
const tabs = () => within(sections()).getAllByRole("link");

async function console_(profile, routes = {}) {
  window.history.replaceState(null, "", "/");
  signIn(profile);
  // the calculation's page reads the scoring model (Phase 9c, C5), and the person's score ahead when it is opened for one
  // (C7); Simulations its context and its runs (R10)
  const server = fakeServer({ ...READS, [`GET ${D}/employees`]: { body: [ROW] }, [MODEL_READ("t1")]: { body: MODEL },
    [`GET ${D}/employees/e1`]: NOT_HERE, ...noExplanation("t1", "e1"), [CONTEXT_READ]: { body: CONTEXT }, [RUNS_READ]: { body: [] }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("the three views (N3116)", () => {
  test("an organisation's administrator: the calculation and Simulations, each with its icon and address", async () => {
    const { user } = await console_({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    expect(tabs().map((a) => a.textContent)).not.toContain("AI provider");
    for (const [name, hash] of [["How this score is calculated", "#/calculation"], ["Simulations", "#/simulations"]]) {
      const link = within(sections()).getByRole("link", { name });
      expect(link).toHaveAttribute("href", hash);
      expect(link.querySelector("svg")).not.toBeNull();
      await user.click(link);
      await waitFor(() => expect(h1()).toHaveTextContent(name));
      expect(window.location.hash).toBe(hash);
      // both pages are built (C5, R10)
      const first = hash === "#/calculation" ? "The formula" : "Runs";
      expect(await screen.findByRole("heading", { level: 2, name: first })).toBeInTheDocument();
    }
  });

  test("a department viewer: the calculation, never Simulations - its address opens the Overview", async () => {
    window.history.replaceState(null, "", "/#/simulations");
    signIn({ role: "dept_viewer", tenant_id: "t1", email: "dev@example.test", department_scope: "Finance" });
    fakeServer(READS);
    render(<App />);
    await screen.findByRole("banner");
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    expect(tabs().map((a) => a.textContent)).toEqual(["Overview", "People", "Trends", "How this score is calculated"]);
  });

  test("the super administrator: AI provider with no organisation open - and with one", async () => {
    // the AI provider's view is built (K8) - it reads its status and the organisations
    const { user } = await console_({ role: "super_admin", tenant_id: null, email: "root@example.test" },
      { "GET /api/v1/organisations": { body: ORGS }, [AI_STATUS_READ]: { body: AI_STATUS } });
    await screen.findByRole("heading", { level: 1, name: "Organisations" });
    const link = within(sections()).getByRole("link", { name: "AI provider" });
    expect(link).toHaveAttribute("href", "#/aiprovider");
    expect(link.querySelector("svg")).not.toBeNull();
    await user.click(link);
    await waitFor(() => expect(h1()).toHaveTextContent("AI provider"));
    expect(window.location.hash).toBe("#/aiprovider");
    expect(await screen.findByRole("heading", { level: 2, name: "Status" })).toBeInTheDocument();
  });
});

// the thirteenth check's SM-8: only the view's key (App.jsx) takes one organisation's run off the screen
test("a run open in one organisation leaves the screen when the address opens another: none of its people, and none of "
  + "it asked for there", async () => {
  const theirs = Object.fromEntries(Object.entries({ ...READS, [CONTEXT_READ]: { body: CONTEXT }, [RUNS_READ]: { body: [] } })
    .map(([key, answer]) => [key.replace("/tenants/t1/", "/tenants/t2/"), answer]));
  const { server, user } = await console_({ role: "super_admin", tenant_id: null, email: "root@example.test" }, {
    "GET /api/v1/organisations": { body: [...ORGS, { ...ORGS[0], id: "t2", name: "Fabrikam" }] }, ...theirs,
    [RUNS_READ]: { body: [row(SENT)] }, [RUN_READ()]: { body: SENT }, [MESSAGES_READ()]: { body: MESSAGES },
    [TRACE_READ()]: { body: trace(SENT) }, ...calculated(SENT) });
  await screen.findByRole("heading", { level: 1, name: "Organisations" });
  window.location.hash = "#/simulations?org=t1";
  await user.click(await screen.findByRole("button", { name: "Open", description: /Payroll check/ }));
  expect(await screen.findByText("to Ana Lima")).toBeInTheDocument();
  window.location.hash = "#/simulations?org=t2";
  await waitFor(() => expect(screen.queryByText("to Ana Lima")).toBeNull());
  expect(await screen.findByText(/No runs yet/)).toBeInTheDocument();
  expect(screen.queryByText(SENT.name)).toBeNull();
  expect(server.requests.filter((r) => r.path.startsWith("/api/v1/tenants/t2/") && r.path.includes(SENT.id))).toEqual([]);
});

describe("the drawer's onCalculation (TR-08)", () => {
  test("closes the drawer and shows the person's calculation - its address names the person", async () => {
    const { user } = await console_({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const drawer = await screen.findByRole("dialog", { name: "Ana Lima" });
    await user.click(within(drawer).getByRole("button", { name: "How it is calculated" }));
    await waitFor(() => expect(h1()).toHaveTextContent("How this score is calculated"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(window.location.hash).toBe("#/calculation?person=e1");
    await waitFor(() => expect(h1()).toHaveFocus());
  });
});

describe("api.js's helpers for the area modules (TR-12)", () => {
  test("each is exported, and builds what the console's own calls build", () => {
    for (const name of ["req", "post", "change", "asShaped", "withCode", "aText", "aNumber", "aRecord", "aBool",
      "aCount", "aTime", "noneOr", "listOf", "numbers", "texts", "bools", "textOrNull"]) {
      expect(typeof api[name], name).toBe("function");
    }
    expect(api.post({ a: 1 })).toEqual({ method: "POST", body: "{\"a\":1}" });
    expect(api.withCode("123456")).toEqual({ method: "POST", body: "{\"code\":\"123456\"}", oneTimeCode: true });
    expect([api.aText("x"), api.aNumber(1), api.aBool(false), api.aCount(0), api.aTime("2026-12-19T09:00:00Z")])
      .toEqual([true, true, true, true, true]);
    expect([api.aCount(-1), api.aTime("soon"), api.aRecord([]), api.textOrNull(" ")]).toEqual([false, false, false,
      null]);
    expect(api.listOf((r) => api.aText(r.id))([{ id: "a" }])).toBe(true);
    expect(api.noneOr(null, api.aText) && api.numbers({ n: 1 }, ["n"]) && api.texts({ t: null }, ["t"])
      && api.bools({ b: true }, ["b"])).toBe(true);
    expect(api.asShaped({ id: "a" }, (b) => api.aText(b.id))).toEqual({ id: "a" });
  });
});
