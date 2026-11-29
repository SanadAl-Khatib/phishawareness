// Phase 8, O5 (BD51-1, security): once a tab has heard that its account left - the browser signed out of it, or
// now answers for another account, both from another tab - nothing more it asks is sent until a sign-in in THIS
// tab: not the reads started in the same moment (the Overview's four), and never as the other account, which the
// tab used to take as its own at its next request. A tab that has shown no account still takes the stored one.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { afterEach, describe, expect, test, vi } from "vitest";
import { getCampaigns, getDepartments, getOrgTrend, getSession, getSummary, logout, setSession } from "./api.js";
import { fakeServer } from "./test/server.js";

const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BOB = { role: "org_admin", tenant_id: "t1", email: "bob@example.test", department_scope: null };
const D = "/api/v1/tenants/t1/dashboard";
const READS = ["summary", "departments", "campaigns", "trend"];
const LOGOUT = "POST /api/v1/auth/logout";
// another tab of this browser: one session cookie, one stored profile
const elsewhere = (profile) => localStorage.setItem("phish_session", JSON.stringify(profile));
const signedOutElsewhere = () => localStorage.removeItem("phish_session");
const reads = () => fakeServer({ ...Object.fromEntries(READS.map((p) => [`GET ${D}/${p}`, { body: {} }])),
                                 [LOGOUT]: { body: { status: "logged_out" } } });
const sentReads = (server) => READS.flatMap((p) => server.sent(`GET ${D}/${p}`));
const fourReads = () => Promise.allSettled([getSummary("t1"), getDepartments("t1"), getCampaigns("t1"),
                                            getOrgTrend("t1")]);
let ear = null;
function heard() {
  const reasons = [];
  const listen = (e) => reasons.push(e.detail);
  window.addEventListener("phish-unauthorized", listen);
  ear = () => window.removeEventListener("phish-unauthorized", listen);
  return reasons;
}
afterEach(() => { ear?.(); ear = null; });

describe("a tab whose account left asks nothing more (O5, BD51-1)", () => {
  test("signed out in another tab: none of four reads started together is sent - said once", async () => {
    const server = reads();
    setSession(ANA);
    signedOutElsewhere();
    const said = heard();
    await fourReads();
    expect(sentReads(server)).toEqual([]);
    expect(said).toEqual([{ code: "signed_out", detail: "", where: null }]);
  });

  test("another account signed in in another tab: none is sent, now or later - the tab never takes it", async () => {
    const server = reads();
    setSession(ANA);
    elsewhere(BOB);
    const said = heard();
    await fourReads();
    await fourReads();
    expect(sentReads(server)).toEqual([]);
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
    expect(getSession()).toEqual(BOB);                           // the other tab's account stays signed in
  });

  test("signed out in another tab, then another account signs in there: still nothing - never that account",
    async () => {
      const server = reads();
      setSession(ANA);
      signedOutElsewhere();
      await fourReads();
      elsewhere(BOB);
      await fourReads();
      expect(sentReads(server)).toEqual([]);
    });

  test("its sign-out sends nothing as the other account", async () => {
    const server = reads();
    setSession(ANA);
    elsewhere(BOB);
    await fourReads();
    expect(await logout()).toBe("other_account");
    expect(server.sent(LOGOUT)).toHaveLength(0);
    expect(getSession()).toEqual(BOB);
  });

  test("signed out elsewhere, its own sign-out still asks the server: that session may still be on", async () => {
    const server = reads();
    setSession(ANA);
    signedOutElsewhere();
    await fourReads();
    expect(await logout()).toBe("signed_out");
    expect(server.sent(LOGOUT)).toHaveLength(1);
  });

  test("a sign-in in this tab makes it that account's again", async () => {
    const server = reads();
    setSession(ANA);
    elsewhere(BOB);
    await fourReads();
    setSession(BOB);                                              // signed in here
    await fourReads();
    expect(sentReads(server)).toHaveLength(4);
  });

  // changed on purpose (FR1, RS3): a tab that has shown no account is a page opened with nobody signed in - not one
  // signed out by setSession(null), which stays nobody's now (below)
  test("a page opened with nobody signed in still takes the stored account at its first request", async () => {
    localStorage.removeItem("phish_session");
    vi.resetModules();
    const page = await import("./api.js");
    const server = reads();
    elsewhere(BOB);
    await Promise.allSettled([page.getSummary("t1")]);
    expect(server.sent(`GET ${D}/summary`)).toHaveLength(1);
  });

  test("signed out here - or a real 401 - the next session read takes no stored account (RS3)", async () => {
    const server = reads();
    setSession(ANA);
    setSession(null);
    elsewhere(BOB);
    await fourReads();
    expect(sentReads(server)).toEqual([]);
  });

  // the re-review's RX: api.js's pageOpenedSignedOut() puts the page back to "opened with nobody signed in" - the
  // tests' setup does that between two tests. Called by the product (a sign-out, a 401) it would quietly undo RS3: the
  // page signed out would take the next stored account again. Only the setup may call it.
  test("only the tests' setup puts a page back to 'opened with nobody signed in' - nothing of the console does",
    () => {
      const root = join(process.cwd(), "src");                        // run from frontend/
      const uses = (f) => (readFileSync(join(root, f), "utf-8").match(/pageOpenedSignedOut\(/g) || []).length;
      const callers = readdirSync(root, { recursive: true }).map(String)
        .filter((f) => /\.jsx?$/.test(f) && !/\.test\.jsx?$/.test(f) && uses(f) > 0)
        .map((f) => f.replace(/\\/g, "/"));
      expect(callers.sort()).toEqual(["api.js", "test/setup.js"]);    // its definition, and the one caller
      expect(uses("api.js")).toBe(1);                                 // the definition alone
    });
});

// FR1 (the security review's RS1, Phase 6b's gap): another tab on "Save your recovery codes" - the browser's one
// session cookie is already the NEW account's, the stored profile still the old one's until the codes are saved.
// Changed on purpose (Phase 8, AS - N1005, N1017): FR1's marker, the other tab's word for it, is gone. This tab's
// requests name its account, and the server refuses another account's session (409) before anything happens: the
// tab, of the old account, gets nothing of the new one and stops as before.
describe("another tab setting up two-step sign-in (RS1)", () => {
  const REFUSED = { status: 409, body: { detail: "This browser is now signed in to another account.",
                                         code: "other_account" } };
  test("this tab, of another account, is refused by the server - and says once that the browser is another "
    + "account's", async () => {
    const server = fakeServer(Object.fromEntries(READS.map((p) => [`GET ${D}/${p}`, REFUSED])));
    setSession(ANA);
    const said = heard();
    await fourReads();
    // started together, the four went - each naming this tab's account, so none was answered as the new one's
    expect(sentReads(server).map((r) => r.headers["X-Console-As"])).toEqual(READS.map(() => "ana%40example.test"));
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
    expect(getSession()).toEqual(ANA);                            // the stored profile is left alone
    await fourReads();
    expect(sentReads(server)).toHaveLength(4);                    // ... and nothing more goes
  });

  test("the same person setting up again elsewhere is still this tab's account: the server answers, the reads go",
    async () => {
      const server = reads();
      setSession(ANA);
      await fourReads();
      expect(sentReads(server)).toHaveLength(4);
    });

  test("a marker left by last night's build is never read: the reads go, the server decides", async () => {
    const server = reads();
    setSession(ANA);
    localStorage.setItem("phish_signing_in", BOB.email);
    await fourReads();
    expect(sentReads(server)).toHaveLength(4);
  });
});
