// Phase 8, O5 (BD51-1, security): once a tab has heard that its account left - the browser signed out of it, or
// now answers for another account, both from another tab - nothing more it asks is sent until a sign-in in THIS
// tab: not the reads started in the same moment (the Overview's four), and never as the other account, which the
// tab used to take as its own at its next request. A tab that has shown no account still takes the stored one.
import { afterEach, describe, expect, test } from "vitest";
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

  test("a tab that has shown no account still takes the stored one at its first request", async () => {
    const server = reads();
    setSession(null);
    elsewhere(BOB);
    await fourReads();
    expect(sentReads(server)).toHaveLength(4);
  });
});
