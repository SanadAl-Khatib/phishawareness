// Phase 8's fix round, U-2 with the manager's call N1128: a sign-in the server ended (inactivity, another browser,
// another account in another tab) keeps the tab's address - the same account signing in again goes on where it was.
// But when ANOTHER account signs in at that tab, the address was written for the one before it: the console starts on
// the Overview, with no settings and no organisation from that address. A page opened fresh on a link (nobody was
// signed in on it before) is still followed after the sign-in - that is the link's purpose. Only fetch is replaced.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, inMinutes, signIn, signInSteps, typeCode } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ENDED = { status: 401, body: { detail: "Signed out after inactivity.", code: "idle" } };
const OF = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, NOT_HERE]));
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BO = { ...ANA, email: "bo@example.test" };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const h1 = () => screen.getByRole("heading", { level: 1 });

beforeEach(() => window.history.pushState(null, "", "/"));
// signed in on `hash` as `first`, whose session the server ends at its first read of Trends; then `next` signs in
async function endedThenSignIn(hash, first, next, routes = {}) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(first);
  const server = fakeServer({ ...OF("t1"), ...OF("t2"), "GET /api/v1/setup/status": { body: { needed: false } },
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, "GET /api/v1/tenants/t2/manage/campaigns": { body: [] },
    ...routes, ...signInSteps({ ...next, signed_in_until: inMinutes(480) }) });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("heading", { name: "Signed out after inactivity" });
  expect(window.location.hash).toBe(hash);                                // the address is kept for the sign-in
  await user.click(screen.getByRole("button", { name: "Sign in again" }));
  const email = await screen.findByLabelText("Email");
  await user.clear(email);
  await user.type(email, next.email);
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  await screen.findByRole("banner");
  return server;
}

describe("another account at a tab whose session ended starts afresh (U-2, N1128)", () => {
  test("on the Overview - nothing of the address the last account's console wrote", async () => {
    await endedThenSignIn("#/trends?weeks=26", ANA, BO,
                          { "GET /api/v1/tenants/t1/dashboard/trend": [ENDED, NOT_HERE] });
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    expect(h1()).toHaveTextContent("Overview");
  });

  // (the session ends at the first read of the list - before the address's organisation was opened: the one this
  // browser remembers, Contoso, is not the address's)
  test("a super administrator's organisation is not taken from it either - the one this browser remembers opens",
    async () => {
      localStorage.setItem("phish_org", "t1");
      const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
      const server = await endedThenSignIn("#/trends?org=t2", OWNER, { ...OWNER, email: "second.owner@example.test" },
        { "GET /api/v1/organisations": [ENDED, { body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")] }] });
      await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
      expect(screen.getByLabelText("Organisation")).toHaveValue("t1");
      expect(h1()).toHaveTextContent("Overview");
      expect(server.requests.filter((r) => r.path.includes("/tenants/t2/"))).toEqual([]);
    });

  test("the same account signing in again goes on where it was", async () => {
    await endedThenSignIn("#/trends?weeks=26", ANA, ANA,
                          { "GET /api/v1/tenants/t1/dashboard/trend": [ENDED, NOT_HERE] });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(window.location.hash).toBe("#/trends?weeks=26");
  });

  test("the administrators' guide says so", () => {
    const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(doc).toContain("An address opens after the sign-in. But where the server ended a sign-in, after "
      + "inactivity for example, and another account signs in at that tab, that account starts on the Overview, with nothing "
      + "of the address.");
  });
});
