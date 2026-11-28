import React from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import App from "./App.jsx";
import { getSession, getSummary } from "./api.js";
import DrawFailed from "./components/DrawFailed.jsx";
import { accountBlock, fakeServer, signIn, signInSteps, typeCode } from "./test/server.js";

// What the console reads from the browser's storage while it draws (the user's Gate 2 answer E2; the manager's
// E2b - N900): the card's "Reload to go on" must be true, so no stored value may break a page on every reload. Each
// is checked where it is read, for the shape the console itself writes; a value of another shape counts as absent
// and is removed - the console draws what it draws without it. The stored values: the profile a sign-in stores
// (`phish_session`) and the organisation the super administrator last opened (`phish_org`). Only fetch and the
// storage are the console's outer world here.
const STATUS = { "GET /api/v1/setup/status": { body: { needed: false } } };
const CARD = "This page could not be shown";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null,
              signed_in_until: "2026-11-27T20:00:00Z" };
const without = (o, key) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
const json = (v) => JSON.stringify(v);
const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
const stored = () => localStorage.getItem("phish_session");

// the profile's slot holding what the console never writes there
const BROKEN = [
  ["not JSON", "{not json"],
  ["an empty text", ""],
  ["JSON null", "null"],
  ["a number", "5"],
  ["a text", json("ana@example.test")],
  ["true", "true"],
  ["a list", "[]"],
  ["a list holding the profile", json([ANA])],
  ["an object without an email", json(without(ANA, "email"))],
  ["an object without a role", json(without(ANA, "role"))],
  ["an email that is an object", json({ ...ANA, email: { address: "ana@example.test" } })],
  ["an email that is a number", json({ ...ANA, email: 5 })],
  ["a role that is a number", json({ ...ANA, role: 5 })],
  ["a role that is null", json({ ...ANA, role: null })],
  ["an organisation that is a number", json({ ...ANA, tenant_id: 5 })],
  ["a department that is an object", json({ ...ANA, department_scope: { name: "HR" } })],
  ["an 8-hour end that is a number", json({ ...ANA, signed_in_until: 5 })],
  ["an 8-hour end that is no time", json({ ...ANA, signed_in_until: "soon" })],
];
// what the console writes there, or wrote in an earlier version - read as today
const WELL = [
  ["a sign-in's profile", ANA],
  ["one kept before the sign-in's 8-hour end was stored (none)", without(ANA, "signed_in_until")],
  ["one whose 8-hour end is null", { ...ANA, signed_in_until: null }],
  ["the super administrator's - no organisation", { ...ANA, role: "super_admin", tenant_id: null }],
  ["a department viewer's", { ...ANA, role: "dept_viewer", department_scope: "HR" }],
  ["one with a field the console does not read", { ...ANA, token: "left by an older console" }],
];

describe("the stored profile (phish_session): another shape counts as none and is removed (E2b, N900)", () => {
  test.each(BROKEN)("%s: no profile, and the slot is emptied", (_, raw) => {
    localStorage.setItem("phish_session", raw);
    expect(getSession()).toBeNull();
    expect(stored()).toBeNull();
  });

  test.each(WELL)("%s: read as stored, and kept", (_, profile) => {
    localStorage.setItem("phish_session", json(profile));
    expect(getSession()).toEqual(profile);
    expect(stored()).toBe(json(profile));
  });

  test.each(BROKEN)("%s: the console draws the signed-out page - never the card", async (_, raw) => {
    const said = vi.spyOn(console, "error").mockImplementation(() => {});
    localStorage.setItem("phish_session", raw);
    const server = fakeServer(STATUS);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: CARD })).toBeNull();
    expect(screen.queryByRole("banner")).toBeNull();                       // nothing of a signed-in console
    expect(stored()).toBeNull();
    expect(server.requests.map((r) => `${r.method} ${r.path}`)).toEqual(["GET /api/v1/setup/status"]);
    expect(said).not.toHaveBeenCalled();
  });

  test.each(WELL)("%s: the console opens on it, as before", async (_, profile) => {
    localStorage.setItem("phish_session", json(profile));
    fakeServer({ ...dashboard("t1"), "GET /api/v1/organisations": { body: [] } });
    render(<App />);
    await screen.findByRole("banner");
    expect(within(accountBlock()).getByText("ana@example.test")).toBeInTheDocument();
    expect(getSession()).toEqual(profile);
  });

  // React's development build throws a caught error once more inside a stand-in event (jsdom prints it as
  // "uncaught"): marked handled here, as DrawFailed.test.jsx does; console.error is muted and read
  function quietCard() {
    const handled = (e) => e.preventDefault();
    window.addEventListener("error", handled);
    onTestFinished(() => window.removeEventListener("error", handled));
    vi.spyOn(console, "error").mockImplementation(() => {});
  }
  function Throws() {
    throw new Error("a page that cannot be drawn");
  }

  test("through the card: after it, a fresh draw (what Reload does) with the bad profile still stored shows the "
       + "signed-out page, and signing in opens the console", async () => {
    quietCard();
    localStorage.setItem("phish_session", json({ ...ANA, email: { address: "ana@example.test" } }));
    render(<DrawFailed><Throws /></DrawFailed>);
    expect(screen.getByRole("heading", { name: CARD })).toBeInTheDocument();
    cleanup();                                                             // Reload: the page drawn afresh
    const profile = without(ANA, "signed_in_until");
    fakeServer({ ...STATUS, ...signInSteps(profile), ...dashboard("t1") });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: CARD })).toBeNull();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Email"), "ana@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await screen.findByRole("banner");
    expect(within(accountBlock()).getByText("ana@example.test")).toBeInTheDocument();
    expect(getSession()).toEqual(profile);                                 // its own profile: stored and read back
  });

  test("the whole console drawn twice - the page, then Reload: the signed-out page both times, never the card",
    async () => {
      quietCard();
      localStorage.setItem("phish_session", json({ ...ANA, role: 5 }));
      fakeServer(STATUS);
      render(<App />);
      expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
      cleanup();
      render(<App />);
      expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: CARD })).toBeNull();
    });

  test("put in its place while this tab is signed in: the next request finds no profile - signed out, as when "
       + "another tab signs out - not \"another account\"", async () => {
    signIn({ email: "ana@example.test" });
    fakeServer({ ...dashboard("t1"), ...STATUS });
    render(<App />);
    await screen.findByRole("banner");
    localStorage.setItem("phish_session", json({ ...ANA, email: 5 }));
    await expect(getSummary("t1")).rejects.toMatchObject({ status: 401 });
    expect(await screen.findByRole("heading", { name: "You are signed out" })).toBeInTheDocument();
    expect(stored()).toBeNull();
  });
});

describe("the remembered organisation (phish_org): the one value the console never writes is removed (E2b, N900)",
  () => {
    function superAdmin() {
      signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
      return fakeServer({ "GET /api/v1/organisations": { body: [{ id: "o1", name: "Contoso",
        created_at: "2026-09-20T08:00:00Z", users: 1, invited: 0, employees: 0 }] } });
    }

    test("an empty one: none is remembered - the console opens as with none, and the slot is emptied", async () => {
      localStorage.setItem("phish_org", "");
      const server = superAdmin();
      render(<App />);
      expect(await screen.findByRole("heading", { name: "Organisations" })).toBeInTheDocument();
      expect(localStorage.getItem("phish_org")).toBeNull();
      expect(server.requests.every((r) => !r.path.includes("/tenants/"))).toBe(true);
    });

    test("an id the list does not hold is kept and opens nothing, as before", async () => {
      localStorage.setItem("phish_org", "gone");
      const server = superAdmin();
      render(<App />);
      expect(await screen.findByRole("heading", { name: "Organisations" })).toBeInTheDocument();
      await waitFor(() => expect(server.sent("GET /api/v1/organisations")).toHaveLength(1));
      expect(localStorage.getItem("phish_org")).toBe("gone");
      expect(server.requests.every((r) => !r.path.includes("/tenants/"))).toBe(true);
    });
  });
