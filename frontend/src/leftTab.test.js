// Phase 8, O5 (BD51-1, security): once a tab has heard that its account left - the browser signed out of it, or
// now answers for another account, both from another tab - nothing more it asks is sent until a sign-in in THIS
// tab: not the reads started in the same moment (the Overview's four), and never as the other account, which the
// tab used to take as its own at its next request. A tab that has shown no account still takes the stored one.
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
});

// FR1 (the security review's RS1, Phase 6b's gap): another tab on "Save your recovery codes" - the browser's one
// session cookie is already the NEW account's, the stored profile still the old one's until the codes are saved.
// That tab says so to the others (its marker, written as the other tab's code writes it); this tab, of the old
// account, sends nothing as the new one.
describe("another tab setting up two-step sign-in (RS1)", () => {
  const SIGNING_IN = "phish_signing_in";
  test("this tab, of another account, sends nothing - and says once that the browser is another account's", async () => {
    const server = reads();
    setSession(ANA);
    localStorage.setItem(SIGNING_IN, BOB.email);                  // the other tab's codes screen opened
    const said = heard();
    await fourReads();
    expect(sentReads(server)).toEqual([]);
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
  });

  test("the same person setting up again elsewhere is still this tab's account", async () => {
    const server = reads();
    setSession(ANA);
    localStorage.setItem(SIGNING_IN, "Ana@Example.test");
    await fourReads();
    expect(sentReads(server)).toHaveLength(4);
  });

  test("a sign-in stored in this browser - the codes saved there - takes the marker's place", async () => {
    const server = reads();
    localStorage.setItem(SIGNING_IN, BOB.email);
    setSession(BOB);                                                // what "I have saved them" stores
    expect(localStorage.getItem(SIGNING_IN)).toBeNull();
    await fourReads();
    expect(sentReads(server)).toHaveLength(4);
  });
});
