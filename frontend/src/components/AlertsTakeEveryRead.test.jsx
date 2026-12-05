// Phase 8, the fourth browser look's B4-1 (with the React re-review's R-3, the manager's N1514 and C9's N1704 / N1705).
// Campaign alerts read with the Overview's campaigns read and add no read of their own (the user's answer of 29 Nov) -
// and they take EVERY campaigns read the console makes anew: the Overview shown again reads again, and that answer
// holds what the server keeps as seen for the account. So what another browser of the account opened is seen here at
// its next read - a department viewer's too, who has no Recompute. Each read is taken once, never one a newer read has
// left behind, never one older than the read taken last. A read that started before a mark's answer came may not hold
// that mark (the server answers each in its own order): what the mark stored is counted on it - as the server stores a
// mark, by the read's own figures - also by a bell drawn again; a read started after the answer is the server's word;
// a 200 that comes once another account signed in here keeps nothing for it. A failed read leaves the alerts as they
// were (the Overview says it failed). Only fetch is replaced (src/test/server.js).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { FIRST_SAY_MS } from "./Announce.jsx";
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
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const go = (user, name) => user.click(within(sections()).getByRole("link", { name }));
// what the opened alerts say once Announce has put it in (FIRST_SAY_MS after the region appears) - "" when they list
// campaigns and have nothing to say
async function said() {
  await act(async () => { await new Promise((resolve) => { setTimeout(resolve, FIRST_SAY_MS + 60); }); });
  return within(region()).getByRole("status").textContent;
}

async function console_(campaigns, profile = ANA, hash = "#/overview", mark = SEEN_OK) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(profile);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [READ]: campaigns, [MARK]: mark,
    "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
                                                   organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}
// an account link pasted over the console, then its page cancelled: the console - and the bell - drawn again
async function linkCancelled(user) {
  await act(async () => { window.location.hash = "#link=violet-harbor-ceramic-47"; });
  await user.click(await screen.findByRole("button", { name: "Cancel" }));
  await screen.findByRole("banner");
}
// c1 3 new; the Overview shown again, its read held; the alerts opened meanwhile - the mark's 200 comes at once
async function markedWhileRead() {
  const late = deferred();
  const { server, user } = await console_([{ body: [CAMP("c1", 3, 0)] }, () => late.promise]);
  await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
  await go(user, "People");
  await go(user, "Overview");                                                      // its read on its way
  await waitFor(() => expect(server.sent(READ)).toHaveLength(2));
  await user.click(bell());
  await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));       // the mark's 200 came
  await user.keyboard("{Escape}");
  return { server, user, late };
}

describe("the alerts take every campaigns read the console makes anew - none of their own (B4-1)", () => {
  test("another browser of the account opened them: seen here when the Overview is shown again - its read only",
    async () => {
      const { server, user } = await console_([{ body: [CAMP("c1", 3, 0), CAMP("c2", 2, 0)] },
                                               { body: [CAMP("c1", 3, 3), CAMP("c2", 2, 2)] }]);
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 5 new"));
      await go(user, "People");
      await go(user, "Overview");                                                  // the Overview reads again
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
      expect(server.sent(READ)).toHaveLength(2);                                  // no read of the alerts' own
      expect(server.sent(MARK)).toEqual([]);
    });

  test("... a department viewer's too, who has no Recompute (the guide's words hold for them)", async () => {
    const { server, user } = await console_([{ body: [CAMP("c1", 4, 1, "Finance")] },
                                             { body: [CAMP("c1", 4, 4, "Finance")] }], DI);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    expect(screen.queryByRole("button", { name: /Recompute/ })).toBeNull();
    await go(user, "People");
    await go(user, "Overview");
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    expect(server.sent(READ)).toHaveLength(2);
  });

  test("the alerts' own read failed: the Overview's read made anew is taken, and the failure no longer said",
    async () => {
      const { user } = await console_([{ status: 503, body: { detail: "The server is busy." } },
                                       { body: [CAMP("c1", 3, 0)] }], ANA, "#/people");
      await user.click(bell());
      expect(await within(region()).findByText("Couldn't load campaigns: The server is busy.")).toBeInTheDocument();
      await user.keyboard("{Escape}");
      await go(user, "Overview");
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
      await user.click(bell());
      expect(within(region()).getByRole("button", { name: "Campaign c1: 3 submitted, 0 reported" }))
        .toBeInTheDocument();
      expect(await said()).toBe("");
    });

  test("a read that fails leaves the alerts as they were - the Overview says it", async () => {
    const { server, user } = await console_([{ body: [CAMP("c1", 3, 0)] },
                                             { status: 503, body: { detail: "The server is busy." } }]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    await go(user, "People");
    await go(user, "Overview");
    await waitFor(() => expect(server.sent(READ)).toHaveLength(2));
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new");
    await user.click(bell());
    expect(await within(region()).findByRole("button", { name: "Campaign c1: 3 submitted, 0 reported" }))
      .toBeInTheDocument();
    expect(await said()).toBe("");
  });

  test("a read a newer one has left behind is never taken - the newer one is", async () => {
    const left = deferred();
    const newer = deferred();
    const { user } = await console_([{ body: [CAMP("c1", 3, 0)] }, () => left.promise, () => newer.promise]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    await go(user, "People");
    await go(user, "Overview");                                                    // a read on its way ...
    await go(user, "People");
    await go(user, "Overview");                                                    // ... and a newer one since
    await act(async () => { left.resolve({ body: [CAMP("c1", 3, 3)] }); });
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new");
    await act(async () => { newer.resolve({ body: [CAMP("c1", 3, 2)] }); });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
  });

  test("the alerts' first read, answered once a newer read was taken, changes nothing - nor says its failure",
    async () => {
      const first = deferred();
      const { user } = await console_([() => first.promise, { body: [CAMP("c1", 3, 1)] }]);
      await go(user, "People");
      await go(user, "Overview");                                                  // a read made anew, answered
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
      await act(async () => { first.resolve({ status: 503, body: { detail: "The server is busy." } }); });
      await settle();
      expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new");
      await user.click(bell());
      expect(within(region()).getByRole("button", { name: "Campaign c1: 3 submitted, 0 reported" }))
        .toBeInTheDocument();
      expect(await said()).toBe("");
    });

  test("... and one answered with campaigns changes nothing either", async () => {
    const first = deferred();
    const { user } = await console_([() => first.promise, { body: [CAMP("c1", 3, 1)] }]);
    await go(user, "People");
    await go(user, "Overview");
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
    await act(async () => { first.resolve({ body: [CAMP("c1", 3, 0)] }); });
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new");
  });
});

describe("a read and a mark that cross (B4-1, N1724)", () => {
  test("a read started after a mark's answer came is the server's word - also where it says less was seen",
    async () => {
      const { server, user } = await console_([{ body: [CAMP("c1", 3, 2)] }, { body: [CAMP("c1", 3, 1)] }]);
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
      await user.click(bell());
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));   // marked: c1 up to 3
      await user.keyboard("{Escape}");
      await go(user, "People");
      await go(user, "Overview");                                                  // read after the mark's 200
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
      expect(server.sent(MARK)).toHaveLength(1);
    });

  test("a read started before a mark's answer came may not hold it: what the mark stored is counted on it",
    async () => {
      const { server, user, late } = await markedWhileRead();
      await act(async () => { late.resolve({ body: [CAMP("c1", 3, 0)] }); });       // answered before the mark's write
      await settle();
      expect(bell()).toHaveAccessibleName("Campaign alerts");
      await user.click(bell());                                                    // ... and nothing to mark again
      await settle();
      expect(server.sent(MARK)).toHaveLength(1);
    });

  test("... also one started while the mark was on its way: what counts is when its answer came", async () => {
    const mark = deferred();
    const late = deferred();
    const { server, user } = await console_([{ body: [CAMP("c1", 3, 0)] }, () => late.promise], ANA, "#/overview",
                                            () => mark.promise);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));                // the mark on its way ...
    await user.keyboard("{Escape}");
    await go(user, "People");
    await go(user, "Overview");                                                    // ... a read started meanwhile
    await waitFor(() => expect(server.sent(READ)).toHaveLength(2));
    await act(async () => { mark.resolve(SEEN_OK); });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    await act(async () => { late.resolve({ body: [CAMP("c1", 3, 0)] }); });       // answered before the mark's write
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts");
  });

  test.each([
    ["another browser had marked more: the larger is kept", CAMP("c1", 5, 4), "Campaign alerts, 1 new", 2],
    ["its figure fell below the mark: nothing new, and nothing to mark again", CAMP("c1", 2, 0), "Campaign alerts", 1],
  ])("... counted as the server stores a mark, by the read's own figures - %s", async (_, answer, name, marks) => {
    const { server, user, late } = await markedWhileRead();
    await act(async () => { late.resolve({ body: [answer] }); });
    await waitFor(() => expect(bell()).toHaveAccessibleName(name));
    await user.click(bell());
    await settle();
    expect(server.sent(MARK)).toHaveLength(marks);
  });

  test("... and a bell drawn again takes that read with what the mark stored - and reads nothing", async () => {
    const late = deferred();
    const { server, user } = await console_([{ body: [CAMP("c1", 3, 0)] }, () => late.promise]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    await go(user, "People");
    await go(user, "Overview");                                                    // its read on its way ...
    await waitFor(() => expect(server.sent(READ)).toHaveLength(2));
    await go(user, "People");                                                      // ... and People shown again
    await user.click(bell());
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    await user.keyboard("{Escape}");
    await act(async () => { late.resolve({ body: [CAMP("c1", 3, 0)] }); });
    await settle();
    await linkCancelled(user);
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts");
    expect(server.sent(READ)).toHaveLength(2);
    await user.click(bell());
    await settle();
    expect(server.sent(MARK)).toHaveLength(1);
  });

  test("a mark's 200 that comes once another account signed in here keeps nothing for it", async () => {
    signIn(ANA);
    document.cookie = "pa_csrf=csrf-1; path=/";
    const late = deferred();
    const held = deferred();
    const server = fakeServer({ [MARK]: () => late.promise, [READ]: () => held.promise });
    const marking = markCampaignsSeen("t1", [{ campaign_id: "c1", submitted: 3 }], null);
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    setSession({ ...ANA, email: "bo@example.test" });                             // another account signs in here
    const seen = [];
    const stop = alertsReads("t1", 0, (list) => seen.push(list[0].seen), () => {});
    await waitFor(() => expect(server.sent(READ)).toHaveLength(1));               // its read on its way
    late.resolve(SEEN_OK);
    await marking;
    held.resolve({ body: [CAMP("c1", 3, 0)] });
    await waitFor(() => expect(seen).toEqual([0]));
    stop();
  });

  test("the alerts are given the reads of their own organisation and round only", async () => {
    signIn(ANA);
    const server = fakeServer({ [READ]: { body: [CAMP("c1", 3, 0)] },
                                "GET /api/v1/tenants/t2/dashboard/campaigns": { body: [CAMP("x1", 1, 0)] } });
    const given = [];
    const stop = alertsReads("t1", 0, (list) => given.push(list.map((c) => c.campaign_id)), () => {});
    await waitFor(() => expect(given).toEqual([["c1"]]));
    await sharedCampaigns("t2", 0, { fresh: true });                              // another organisation
    await sharedCampaigns("t1", 1, { fresh: true });                              // another round
    await sharedCampaigns("t1", 0, { fresh: true });                              // its own, made anew
    await waitFor(() => expect(given).toEqual([["c1"], ["c1"]]));
    stop();
    await sharedCampaigns("t1", 0, { fresh: true });                              // stopped: given nothing more
    expect(given).toEqual([["c1"], ["c1"]]);
    expect(server.sent(READ)).toHaveLength(4);
  });
});

describe("the administrators' guide (B4-1, N1705)", () => {
  test("it says when another browser follows - in words true for every role", () => {
    const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(doc).toContain("opening the alerts in one browser marks them seen in every other browser after its next "
      + "read (the Overview opened again, a reload, or - where you may - a Recompute), and another account at the "
      + "same browser has its own count.");
  });
});
