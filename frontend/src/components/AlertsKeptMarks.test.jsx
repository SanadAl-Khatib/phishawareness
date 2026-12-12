// Phase 8, the small re-review's R56-3 (the React review) with S56-3 (the security review): what this tab's marks stored
// (`kept`, B4-1's N1724) was laid on EVERY read given later - a read left behind and given late (N1725) got the marks
// it already held, and another account's (its account had signed in since, the read started after the 200); and since
// N1511 a 200 can mean "nothing stored" (the viewer was moved to another department): its figures were still counted,
// on the new department's read too, by campaign id - in the alerts on show as well. Now a kept mark counts only on a
// read that may not hold it (one that started before its 200 came) and of the department it was made under; the
// alerts count a 200 only while the read on show is of that department; and another account's coming empties what was
// kept. Only fetch is replaced (the alerts' own module state, api.js, runs as it is).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { alertsReads, markCampaignsSeen, setSession, sharedCampaigns } from "../api.js";
import { deferred, fakeServer, sections, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const READ = `GET ${D}/campaigns`;
const MARK = `POST ${D}/campaigns/seen`;
const SEEN_OK = { body: { status: "seen" } };
const CAMP = (id, submitted, seen, department = null) => ({ campaign_id: id, name: `Campaign ${id}`,
  vector: "credential_harvest", tier: 2, targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0,
  seen, department });
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const DI = { role: "dept_viewer", tenant_id: "t1", email: "di@example.test", department_scope: "Finance" };
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const go = (user, name) => user.click(within(sections()).getByRole("link", { name }));

// the module as a page signed in as `profile` would have it; `routes` answer the reads and the marks
function signedIn(profile, routes) {
  signIn(profile);
  setSession(profile);
  document.cookie = "pa_csrf=csrf-1; path=/";
  return fakeServer(routes);
}

describe("a kept mark counts only on a read that may not hold it (R56-3)", () => {
  // changed on purpose (the code review's C56b-8 (b)): its read started after Ana's 200, so the read's own number kept
  // her mark off it (`m.at >= asked.n`) - it stayed green with `kept = []` gone from nextAccount. Now the read starts
  // BEFORE her 200 came (her mark may count on it, as on her own read) and is given after Bo's sign-in: only his
  // coming, which empties what was kept, keeps her mark off it
  test("a read left behind and given late carries none of another account's marks", async () => {
    const held = deferred();
    const server = signedIn(ANA, { [MARK]: SEEN_OK, [READ]: () => held.promise });
    const seen = [];
    const stop = alertsReads("t1", 1, (list) => seen.push(list[0].seen), () => {});   // Ana's alerts' read
    await waitFor(() => expect(server.sent(READ)).toHaveLength(1));
    await markCampaignsSeen("t1", [{ campaign_id: "c1", submitted: 3 }], null);   // her 200, after it started: kept
    setSession({ ...ANA, email: "bo@example.test" });                             // Bo signs in at this tab
    held.resolve({ body: [CAMP("c1", 3, 0)] });                                  // given late, after his sign-in
    await waitFor(() => expect(seen).toEqual([0]));
    stop();
  });

  test("... nor a mark of its own that it holds already - where the server's seen went down since (N1504)",
    async () => {
      const first = deferred();
      const newer = deferred();
      const server = signedIn(ANA, { [MARK]: SEEN_OK, [READ]: [() => first.promise, () => newer.promise] });
      await markCampaignsSeen("t1", [{ campaign_id: "c1", submitted: 3 }], null);
      const seen = [];
      const stop = alertsReads("t1", 2, (list) => seen.push(list[0].seen), () => {});  // started after the 200
      await waitFor(() => expect(server.sent(READ)).toHaveLength(1));
      const later = sharedCampaigns("t1", 2, { fresh: true });
      await waitFor(() => expect(server.sent(READ)).toHaveLength(2));
      first.resolve({ body: [CAMP("c1", 5, 0)] });          // the account's rows were dropped (a role changed)
      await waitFor(() => expect(seen).toEqual([0]));
      newer.resolve({ body: [CAMP("c1", 5, 0)] });
      await later;
      stop();
    });
});

describe("a mark counts only on a read of the department it was made under (S56-3)", () => {
  test("a viewer moved to Sales: the mark Finance's alerts sent counts nothing on Sales' read that started before "
    + "its 200 came", async () => {
    const held = deferred();
    const server = signedIn(DI, { [MARK]: SEEN_OK, [READ]: () => held.promise });
    const seen = [];
    const stop = alertsReads("t1", 3, (list) => seen.push(list[0].seen), () => {});
    await waitFor(() => expect(server.sent(READ)).toHaveLength(1));               // started before the 200
    await markCampaignsSeen("t1", [{ campaign_id: "c1", submitted: 2 }], "Finance");
    held.resolve({ body: [CAMP("c1", 1, 0, "Sales")] });                         // the server stored nothing
    await waitFor(() => expect(seen).toEqual([0]));
    stop();
  });

  test("... and on the same department's read it does count (the server stored it)", async () => {
    const held = deferred();
    const server = signedIn(DI, { [MARK]: SEEN_OK, [READ]: () => held.promise });
    const seen = [];
    const stop = alertsReads("t1", 4, (list) => seen.push(list[0].seen), () => {});
    await waitFor(() => expect(server.sent(READ)).toHaveLength(1));
    await markCampaignsSeen("t1", [{ campaign_id: "c1", submitted: 2 }], "Finance");
    held.resolve({ body: [CAMP("c1", 3, 0, "Finance")] });
    await waitFor(() => expect(seen).toEqual([2]));
    stop();
  });

  test("the alerts on show: Sales' read came while Finance's mark was on its way - its 200 changes nothing there",
    async () => {
      window.history.replaceState(null, "", "/#/overview");
      const mark = deferred();
      signIn(DI);
      document.cookie = "pa_csrf=csrf-1; path=/";
      const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
        (p) => [`GET ${D}/${p}`, NOT_HERE])), [MARK]: () => mark.promise,
        [READ]: [{ body: [CAMP("c1", 2, 0, "Finance")] }, { body: [CAMP("c1", 1, 0, "Sales")] }] });
      render(<App />);
      await screen.findByRole("banner");
      const user = userEvent.setup();
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
      await user.click(bell());                                                  // Finance's mark on its way
      await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
      await user.keyboard("{Escape}");
      await go(user, "People");
      await go(user, "Overview");                                                // moved: Sales' read
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
      await act(async () => { mark.resolve(SEEN_OK); });
      await settle();
      expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new");
    });
});
