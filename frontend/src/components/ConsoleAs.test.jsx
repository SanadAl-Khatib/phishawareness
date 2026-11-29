// Phase 8, AS (N1005, N1017) through the console: the server's 409 for another account's session ends the console
// exactly as the console's own check does - "Signed in to another account", nobody signed out, the stored profile
// left alone, nothing more sent - for the request already on its way when another tab signs in, and for the case
// only the server can see (another tab's set-up holds the cookie while the stored profile is still this tab's: the
// security review's RS1). The set-up's tab keeps no address in this browser's storage; once its codes are saved, the
// console's requests name its new account. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { LOGIN, deferred, fakeServer, inMinutes, signIn } from "../test/server.js";

const D = "/api/v1/tenants/t1/dashboard";
const AS = "X-Console-As";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BOB = { role: "org_admin", tenant_id: "t1", email: "bob@example.test", department_scope: null };
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2,
                  Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1,
                  employees_with_breached_submission: 1, scope: { department: null } };
const REFUSED = { status: 409, body: { detail: "This browser is now signed in to another account.",
                                       code: "other_account" } };
const SESSION = "GET /api/v1/auth/session";
const LOGOUT = "POST /api/v1/auth/logout";
const RECOMPUTE = "POST /api/v1/tenants/t1/recompute";
const dashboard = (answer) => Object.fromEntries(["summary", "departments", "campaigns", "trend"]
  .map((read) => [`GET ${D}/${read}`, typeof answer === "function" ? answer(read) : answer]));
const answers = (read) => ({ body: { summary: SUMMARY, departments: [], campaigns: [], trend: { points: [] } }[read] });
const unauthorized = [];
const heard = () => {
  const listen = (e) => unauthorized.push(e.detail);
  window.addEventListener("phish-unauthorized", listen);
  return () => { window.removeEventListener("phish-unauthorized", listen); unauthorized.length = 0; };
};

describe("the server's 409 ends the console as its own check does (N1005)", () => {
  test("another tab's set-up holds the cookie, the stored profile is still Ana's: the reads go naming Ana - the "
    + "first 409 shows \"Signed in to another account\", said once; nobody signed out; Ana's profile stays", async () => {
    signIn(ANA);
    const server = fakeServer({ ...dashboard(REFUSED), [SESSION]: REFUSED, [LOGOUT]: { body: {} } });
    const done = heard();
    try {
      render(<App />);
      expect(await screen.findByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
      expect(server.sent(`GET ${D}/summary`).map((r) => r.headers[AS])).toEqual([encodeURIComponent(ANA.email)]);
      expect(unauthorized).toEqual([{ code: "other_account", detail: "", where: null }]);
      expect(JSON.parse(localStorage.getItem("phish_session"))).toEqual(ANA);
      expect(server.sent(LOGOUT)).toHaveLength(0);
    } finally {
      done();
    }
  });

  test("a change already on its way when another tab signs in as Bob: its 409 shows the same screen; Bob stays",
    async () => {
      signIn(ANA);
      const late = deferred();
      const server = fakeServer({ ...dashboard(answers), [RECOMPUTE]: () => late.promise, [LOGOUT]: { body: {} } });
      const user = userEvent.setup();
      render(<App />);
      await user.click(await screen.findByRole("button", { name: /Recompute/ }));
      await waitFor(() => expect(server.sent(RECOMPUTE)).toHaveLength(1));
      localStorage.setItem("phish_session", JSON.stringify(BOB));      // another tab signed in as Bob
      late.resolve(REFUSED);
      expect(await screen.findByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
      expect(server.sent(RECOMPUTE)[0].headers[AS]).toBe(encodeURIComponent(ANA.email));
      expect(JSON.parse(localStorage.getItem("phish_session"))).toEqual(BOB);
      expect(server.sent(LOGOUT)).toHaveLength(0);
      expect(screen.queryByText(/Recompute failed/)).toBeNull();        // the end is said, not a failure
    });
});

describe("the set-up's tab (N1017)", () => {
  const OP = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null };
  const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
  const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];

  test("\"Save your recovery codes\" keeps no address in this browser's storage; once they are saved, the console's "
    + "requests name the new account - the question whose session it is names none", async () => {
    const server = fakeServer({
      "GET /api/v1/setup/status": { body: { needed: false } },
      [LOGIN]: { body: { next: "set_up", expires_at: inMinutes(30), email: OP.email } },
      "POST /api/v1/auth/totp/start": { body: KEY },
      "POST /api/v1/auth/totp/confirm": { body: { ...OP, recovery_codes: CODES } },
      [SESSION]: { body: { ...OP, signed_in_until: inMinutes(480), idle_until: inMinutes(30), now: inMinutes(0) } },
      ...dashboard(answers),
    });
    const user = userEvent.setup();
    render(<App />);
    await user.type(await screen.findByLabelText("Email"), OP.email);
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    localStorage.setItem("phish_session", JSON.stringify(ANA));      // another tab signed in as Ana meanwhile
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await screen.findByRole("heading", { name: "Save your recovery codes" });
    const kept = Object.keys(localStorage).map((k) => `${k}=${localStorage.getItem(k)}`).join("\n");
    expect(kept).not.toContain(OP.email);
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await screen.findByText("Employees scored");
    expect(server.sent(SESSION)[0].headers[AS]).toBeUndefined();     // "whose is it now?" - no account named
    expect(server.sent(`GET ${D}/summary`).map((r) => r.headers[AS])).toEqual([encodeURIComponent(OP.email)]);
  });
});
