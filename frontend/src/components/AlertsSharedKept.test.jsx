// Phase 8, the React re-review's R-3 with the manager's N1514. Campaign alerts read with the Overview's campaigns read,
// and add no read of their own (the user's answer of 29 Nov): the answer is shared for the organisation and the round
// (a Recompute is a new round). A bell drawn again for the same answer - the console shown again after an account
// link's page was cancelled, say - took that answer as it was BEFORE its own marks, and counted again what it had just
// marked. After a mark's 200 the shared answer is brought up to date - each campaign named seen up to the figure sent,
// as the bell counts it - and only the answer the mark came from: one read since says what the server holds. Another
// browser of the account follows at its next read (a reload, or a Recompute) - the guide says so. Only fetch is
// replaced (the history is jsdom's).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, sections, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const READ = `GET ${D}/campaigns`;
const MARK = `POST ${D}/campaigns/seen`;
const SEEN_OK = { body: { status: "seen" } };
const CAMP = (id, submitted, seen) => ({ campaign_id: id, name: `Campaign ${id}`, vector: "credential_harvest",
  tier: 2, targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen, department: null });
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });

async function console_(hash, campaigns, mark = SEEN_OK) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(ANA);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
    [READ]: campaigns, [MARK]: mark,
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

describe("a bell drawn again does not count again what it marked (R-3, N1514)", () => {
  test("marked, then the console drawn again on People: nothing new, and nothing read again", async () => {
    const { server, user } = await console_("#/people", { body: [CAMP("c1", 3, 0), CAMP("c2", 2, 1)] });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 4 new"));
    await user.click(bell());
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));     // marked: the count goes
    await user.keyboard("{Escape}");
    await linkCancelled(user);
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts");
    expect(server.sent(READ)).toHaveLength(1);                                       // no read of its own
    await user.click(bell());                                                        // ... and nothing to mark again
    await settle();
    expect(server.sent(MARK)).toHaveLength(1);
  });

  test("a mark that failed changes nothing: the bell drawn again counts it all", async () => {
    const { user } = await console_("#/people", { body: [CAMP("c1", 3, 0)] },
                                    { status: 503, body: { detail: "The server is busy." } });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    await user.click(bell());
    await screen.findByText(/^Couldn't mark these as seen/);
    await user.keyboard("{Escape}");
    await linkCancelled(user);
    await settle();
    expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new");
  });

  test("a mark answered after a newer read changes nothing in it: the newer read says what the server holds",
    async () => {
      const late = deferred();
      const { server, user } = await console_("#/overview", { body: [CAMP("c1", 3, 0)] }, () => late.promise);
      server.on("POST /api/v1/tenants/t1/recompute", { body: { scored: 3 } });
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
      await user.click(bell());
      await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));                 // on its way
      await user.keyboard("{Escape}");
      server.on(READ, { body: [CAMP("c1", 5, 0)] });                                 // read before the mark was stored
      await user.click(screen.getByRole("button", { name: /Recompute/ }));          // a new round: read again
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 5 new"));
      await user.click(within(sections()).getByRole("link", { name: "People" }));
      await act(async () => { late.resolve(SEEN_OK); });
      await settle();
      await linkCancelled(user);
      await settle();
      expect(bell()).toHaveAccessibleName("Campaign alerts, 5 new");
      expect(server.sent(READ)).toHaveLength(2);
    });

  test("the administrators' guide says when another browser follows", () => {
    const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(doc).toContain("opening the alerts in one browser marks them seen in every other browser after its next "
      + "read (a reload, or a Recompute), and another account at the same browser has its own count.");
  });
});
