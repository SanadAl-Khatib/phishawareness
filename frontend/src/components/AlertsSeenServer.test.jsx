// Phase 8, N1404 = D (the user's answer of 30 Nov, "2. D"): Campaign alerts' "seen" is remembered ON THE SERVER, PER
// ACCOUNT. The campaigns read gives each campaign's `seen` - what THIS account was shown of its submissions; "new" is
// what the alerts show less that, never below 0. Opening them marks what they show (POST .../campaigns/seen, with the
// figures shown): the six shown first, then every other campaign of the read whose `seen` is larger than its figure
// (N1505), at most 50, and nothing that would change nothing - no request at all when all is as stored. A mark that
// fails is said, and nothing is called seen; the next opening marks again (never a loop). A 200 that is not the
// server's answer is no mark (N1571). The read's `seen` is a whole number, 0 or more (N1570). The browser keeps
// nothing of it, and what earlier versions kept there is removed when the console loads - every organisation's, signed
// in or not; storage that refuses is no error. Only fetch (and, once, the storage) is replaced.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const MARK = `POST ${D}/campaigns/seen`;
const SEEN_OK = { body: { status: "seen" } };
const CAMP = (id, submitted, seen) => ({ campaign_id: id, name: `Campaign ${id}`, vector: "credential_harvest",
  tier: 2, targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen, department: null });
const OLD = (tid) => `phish_campaign_alerts_${tid}`;
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const marked = (server) => server.sent(MARK).map((r) => r.json());

async function console_(campaigns, mark = SEEN_OK) {
  window.history.replaceState(null, "", "/#/overview");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/campaigns`]: { body: campaigns }, [MARK]: mark });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("what is new is the account's, kept on the server (N1404)", () => {
  test("new: what each campaign shows less what this account was shown - from the read, never below 0", async () => {
    await console_([CAMP("c1", 3, 2), CAMP("c2", 4, 4), CAMP("c3", 1, 5)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
  });

  test("opened: what it shows is marked on the server, with the figures it showed - and the count goes", async () => {
    const { server, user } = await console_([CAMP("c1", 3, 2), CAMP("c2", 4, 4), CAMP("c3", 1, 5)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    // c2 is as stored: not named; c3's figure fell below what was seen: brought down to what it shows
    expect(marked(server)).toEqual([{ campaigns: [{ campaign_id: "c1", submitted: 3 },
                                                  { campaign_id: "c3", submitted: 1 }], department: null }]);
    expect(server.sent(MARK)[0].headers["X-CSRF-Token"]).toBe("csrf-1");      // a change, as every change
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    expect(screen.queryByText("1", { selector: ".alerts-badge" })).toBeNull();
  });

  test("... then every other campaign of the read whose seen is larger than its figure - listed or not (N1505)",
    async () => {
      const read = [1, 2, 3, 4, 5, 6].map((n) => CAMP(`n${n}`, n, 0))           // the six shown, all new
        .concat([CAMP("n7", 8, 8), CAMP("n8", 9, 12), CAMP("z", 0, 3)]);         // as stored; fell; none now
      const { server, user } = await console_(read);
      await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
      await user.click(bell());
      await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
      expect(marked(server)[0].campaigns)
        .toEqual([1, 2, 3, 4, 5, 6].map((n) => ({ campaign_id: `n${n}`, submitted: n }))
        .concat([{ campaign_id: "n8", submitted: 9 }, { campaign_id: "z", submitted: 0 }]));
    });

  test("... at most 50 in one mark - the six shown first", async () => {
    const read = [1, 2, 3, 4, 5, 6].map((n) => CAMP(`n${n}`, n, 0))
      .concat(Array.from({ length: 60 }, (_, i) => CAMP(`f${i}`, 0, 1)));
    const { server, user } = await console_(read);
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    const names = marked(server)[0].campaigns.map((c) => c.campaign_id);
    expect(names).toHaveLength(50);
    expect(names.slice(0, 6)).toEqual(["n1", "n2", "n3", "n4", "n5", "n6"]);
  });

  test("a mark counts until the next read says otherwise - its seen is the server's again", async () => {
    const { server, user } = await console_([CAMP("c1", 3, 2)]);
    server.on(`GET ${D}/campaigns`, { body: [CAMP("c1", 3, 1)] });            // another tab of the account lowered it
    server.on("POST /api/v1/tenants/t1/recompute", { body: { scored: 3 } });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
    await user.click(bell());
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));     // marked: c1 up to 3
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: /Recompute/ }));            // a new round: read again
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
  });

  // changed on purpose (B4-1, N1724): a read started before the mark's answer came may not hold the mark - the server
  // answers the two in its own order - so the mark counts on it too (it said "2 new": the read's figure alone)
  test("... and one answered after a newer read started counts on it too: that read may not hold the mark",
    async () => {
      const late = deferred();
      const { server, user } = await console_([CAMP("c1", 3, 2)], () => late.promise);
      server.on(`GET ${D}/campaigns`, { body: [CAMP("c1", 3, 1)] });
      server.on("POST /api/v1/tenants/t1/recompute", { body: { scored: 3 } });
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
      await user.click(bell());
      await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));       // on its way
      await user.keyboard("{Escape}");
      await user.click(screen.getByRole("button", { name: /Recompute/ }));
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
      await act(async () => { late.resolve(SEEN_OK); });
      await settle();
      expect(bell()).toHaveAccessibleName("Campaign alerts");                 // c1: the smaller of 3 and max(1, 3)
    });

  test("all as stored: opening sends no mark at all", async () => {
    const { server, user } = await console_([CAMP("c1", 3, 3), CAMP("c2", 0, 0)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    await user.click(bell());
    await settle();
    expect(server.sent(MARK)).toEqual([]);
  });

  test("a mark that fails is said - nothing is called seen; the next opening marks again, once", async () => {
    const { server, user } = await console_([CAMP("c1", 3, 2)],
      [{ status: 503, body: { detail: "The server is busy." } }, SEEN_OK]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
    await user.click(bell());
    expect(await within(region()).findByText(
      "Couldn't mark these as seen: The server is busy. They stay new until you open the alerts again."))
      .toBeInTheDocument();
    expect(within(region()).getByRole("status")).toHaveTextContent(/^Couldn't mark these as seen/);
    expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new");
    await user.keyboard("{Escape}");
    await settle();
    expect(server.sent(MARK)).toHaveLength(1);                                  // no loop
    await user.click(bell());
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    expect(server.sent(MARK)).toHaveLength(2);
  });

  test("a 200 that is not the server's answer is no mark: said, and nothing is called seen (N1571)", async () => {
    const { user } = await console_([CAMP("c1", 3, 2)], { body: { campaigns_seen: 1 } });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
    await user.click(bell());
    expect(await within(region()).findByText(/^Couldn't mark these as seen: /)).toBeInTheDocument();
    expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new");
  });

  test.each([
    ["without it", (c) => { const { seen, ...rest } = c; return rest; }],
    ["below 0", (c) => ({ ...c, seen: -1 })],
    ["not whole", (c) => ({ ...c, seen: 1.5 })],
    ["a text", (c) => ({ ...c, seen: "2" })],
  ])("the read's seen %s is another shape - a failed read (N1570)", async (_, broken) => {
    const { user } = await console_([broken(CAMP("c1", 3, 2))]);
    await user.click(bell());
    expect(await within(region()).findByText(
      "Couldn't load campaigns: The server did not answer properly (200) - try again in a moment.")).toBeInTheDocument();
  });
});

describe("the browser keeps nothing of it", () => {
  test("opening writes nothing to the browser's storage", async () => {
    const { server, user } = await console_([CAMP("c1", 3, 2)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    expect(Object.keys(localStorage).filter((k) => k.startsWith("phish_campaign_alerts_"))).toEqual([]);
  });

  test("what earlier versions kept is removed when the console loads - every organisation's - signed in", async () => {
    localStorage.setItem(OLD("t1"), JSON.stringify({ c1: 0 }));
    localStorage.setItem(OLD("t2"), JSON.stringify({ c9: 4 }));
    localStorage.setItem("phish_org", "t2");
    await console_([CAMP("c1", 3, 2)]);
    expect(localStorage.getItem(OLD("t1"))).toBeNull();
    expect(localStorage.getItem(OLD("t2"))).toBeNull();
    expect(localStorage.getItem("phish_org")).toBe("t2");                       // nothing else is touched
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));   // the server's, not c1: 0
  });

  test("... and signed out", async () => {
    localStorage.setItem(OLD("t1"), "{}");
    localStorage.setItem(OLD("t7"), "{}");
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await screen.findByLabelText("Email");
    expect(localStorage.getItem(OLD("t1"))).toBeNull();
    expect(localStorage.getItem(OLD("t7"))).toBeNull();
  });

  test("storage that refuses is no error: the console is drawn", async () => {
    localStorage.setItem(OLD("t1"), "{}");
    const refuse = vi.spyOn(Storage.prototype, "removeItem").mockImplementation(function removeItem(key) {
      if (String(key).startsWith("phish_campaign_alerts_")) throw new DOMException("refused", "SecurityError");
    });
    await console_([CAMP("c1", 3, 2)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
    expect(refuse).toHaveBeenCalledWith(OLD("t1"));
  });

  // changed on purpose (B4-1, N1705): the occasions of the next read, in words true for a department viewer too
  test("the administrators' guide says so", () => {
    const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(doc).toContain("What you were shown is kept on the server for your account, not in the browser: opening the "
      + "alerts in one browser marks them seen in every other browser after its next read (the Overview opened again, "
      + "a reload, or - where you may - a Recompute), and another account at the same browser has its own count.");
    // changed on purpose (the code review's C56b-4, its twin in the accessibility statement): it said "When marking
    // them fails, the alerts say so, and they stay new until you open them again." - a failure answered after the
    // alerts were closed is said nowhere (AlertsBell: only in its own opening), and the next opening marks again
    expect(doc).toContain("When marking them fails, they stay new, and their next opening marks them again; the "
      + "alerts say so while they are open - a failure answered after they were closed is not said.");
    // ... the code it rests on: a failed mark is said only in its own opening and for its own read
    expect(readFileSync(join(process.cwd(), "src", "components", "AlertsBell.jsx"), "utf-8"))
      .toContain("markFail && markFail.read === read && markFail.opening === opening");
  });
});
