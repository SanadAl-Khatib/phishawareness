// Phase 8 (chat 56, C15 item 1 - S11's N1816, the review's C56b-3): the GoPhish sync passes over a recipient, or a
// campaign, whose text GoPhish sent holds a NUL character (0x00) - no database is given one - and its answer counts them
// (`recipients_not_synced`, `campaigns_not_synced`: backend schemas.py GoPhishSyncResult, gophish_sync.sync_tenant).
// After "Sync now" what was not synced is SAID where the sync's result is said - the panel's status line, which stays:
// how many recipients, how many campaigns, why, and that the server log says which; nothing new when both are 0 or
// absent (an older server). The answer's shape is checked as a change's is (C-4, N1131): of another shape, or no JSON
// at all, it is said as made - never drawn, never "try again" - and the campaigns are read again, as after any sync.
// Only fetch is replaced.
import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { fakeServer } from "../test/server.js";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const SYNC = `POST ${M}/integration/gophish/sync`;
const CAMPAIGNS = `GET ${M}/integration/gophish/campaigns`;
const GOPHISH = { configured: true, base_url: "https://127.0.0.1:3333", reachable: true, campaign_count: 2,
  error: null, api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };
const GP_CAMPAIGNS = [{ id: 17, name: "Invoice lure", status: "In progress",
  stats: { opened: 3, clicked: 1, submitted: 0 }, linked: true }];
// the answer as the backend gives it (gophish_sync.sync_tenant at ff0c526): two campaigns synced, one of them with two
// recipients left out; one campaign not synced (its id shown with "?" for the NUL)
const NOT_SYNCED = "Its id or its name in GoPhish holds a NUL character (0x00), which cannot be stored.";
const ANSWER = { campaigns_synced: 3, employees_created: 1, events_ingested: 12, skipped_existing: 4,
  details: [{ gophish_id: "17", name: "Invoice lure", events_ingested: 12, stats: { sent: 9 }, recipients_not_synced: 2 },
            { gophish_id: "18", name: "Parcel notice", events_ingested: 0, stats: {}, recipients_not_synced: 0 },
            { gophish_id: "1?", name: null, not_synced: NOT_SYNCED }],
  recipients_not_synced: 2, campaigns_not_synced: 1 };
const SYNCED = "Synced 3 campaign(s): 12 new event(s) ingested, 4 already known.";
const WHY = "a text of theirs in GoPhish holds a NUL character (0x00) or is too long, so it cannot be stored. The server log says which.";
// chat 77 (N3966): a campaign may also be one that GoPhish did not give; said only where campaigns were left
const WHY_CAMPAIGN = WHY.replace("stored.", "stored, or GoPhish could not give the campaign.");
const UNREAD = "Synced, but the server's answer could not be read - sync again to see what was synced and what was not.";

// "Sync now" pressed, its answer `answer` (or a proxy's page: a 200 that is no JSON); waits until the sync is done -
// its own read of the campaigns too (the button is "Sync now" again, no longer busy): the line must still say it then
async function sync(answer, { page = false } = {}) {
  const server = fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
    [CAMPAIGNS]: { body: GP_CAMPAIGNS }, [SYNC]: { body: answer } });
  if (page) {
    const fake = globalThis.fetch;
    vi.stubGlobal("fetch", async (url, opts = {}) => (
      (opts.method || "GET").toUpperCase() === "POST" && new URL(String(url), "http://console.test").pathname
        === `${M}/integration/gophish/sync`
        ? new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } })
        : fake(url, opts)));
  }
  render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
  const user = userEvent.setup();
  await screen.findByText(/^connected to/);
  const [line] = screen.getAllByRole("status");          // the panel's one status line, there from the start
  const [alert] = screen.getAllByRole("alert");
  await user.click(screen.getByRole("button", { name: "Sync now" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Sync now" })).not.toHaveAttribute("aria-disabled"));
  return { server, line, alert, user };
}

describe("what the GoPhish sync could not sync is said where its result is said (N1816)", () => {
  test("recipients and campaigns: after what was synced - how many of each, why, and where to look", async () => {
    const { line, alert } = await sync(ANSWER);
    expect(screen.getByRole("table")).toBeInTheDocument();          // the sync's own read of the campaigns came
    expect(line.textContent).toBe(`${SYNCED} Not synced: 2 recipient(s) and 1 campaign(s) - ${WHY_CAMPAIGN}`);
    expect(alert.textContent).toBe("");
  });

  // chat 75, fable-2 of the check of the fixes (N3856): a sync that only corrected dates answered "0 new event(s)
  // ingested", and at the next Recompute the scores of old campaigns' people went down with no word of why
  test("campaigns that got their launch date: how many, and what is left to do", async () => {
    const { line } = await sync({ ...ANSWER, recipients_not_synced: 0, campaigns_not_synced: 0, campaigns_redated: 2 });
    expect(line.textContent).toBe(`${SYNCED} 2 campaign(s) now have the date of their launch in GoPhish - recompute to `
      + "bring the scores up to date.");
  });

  test("... before what was not synced; and no word of dates when none was corrected", async () => {
    expect((await sync({ ...ANSWER, campaigns_redated: 1 })).line.textContent).toBe(`${SYNCED} 1 campaign(s) now have the `
      + `date of their launch in GoPhish - recompute to bring the scores up to date. Not synced: 2 recipient(s) and 1 `
      + `campaign(s) - ${WHY_CAMPAIGN}`);
    cleanup();
    expect((await sync({ ...ANSWER, campaigns_redated: 0 })).line.textContent).not.toMatch(/date/);
    cleanup();
    expect((await sync(ANSWER)).line.textContent).not.toMatch(/date/);          // an older server: no such count
  });

  // chat 77 (N3883): the sync's answer counted both since N3860 and N3862, and the console said nothing of them. The
  // words on the date hold for both ways to it: the number put right by hand, and a GoPhish set up anew (N3963)
  test("campaigns that kept their date, and people who were removed: how many, why, and where to look", async () => {
    const none = { ...ANSWER, recipients_not_synced: 0, campaigns_not_synced: 0 };
    const kept = "1 campaign(s) kept their date, because they have results from before GoPhish launched the campaign of "
      + "their number. That is right for one that had another number before. If GoPhish was set up anew, "
      + "docs/GoPhish_Integration.md, section 4, says what to do. The server log says which.";
    const removed = "3 recipient(s) left out: they were removed from the roster.";
    expect((await sync({ ...none, campaigns_date_kept: 1 })).line.textContent).toBe(`${SYNCED} ${kept}`);
    cleanup();
    expect((await sync({ ...none, recipients_removed: 3 })).line.textContent).toBe(`${SYNCED} ${removed}`);
    cleanup();
    expect((await sync({ ...ANSWER, campaigns_redated: 2, campaigns_date_kept: 1, recipients_removed: 3 })).line.textContent)
      .toBe(`${SYNCED} 2 campaign(s) now have the date of their launch in GoPhish - recompute to bring the scores up to `
        + `date. ${kept} ${removed} Not synced: 2 recipient(s) and 1 campaign(s) - ${WHY_CAMPAIGN}`);
    cleanup();
    expect((await sync({ ...none, campaigns_date_kept: 0, recipients_removed: 0 })).line.textContent).toBe(SYNCED);
  });

  test("campaigns whose number is another one's in GoPhish now: how many, what became of it, and where to look (N3960)", async () => {
    const none = { ...ANSWER, recipients_not_synced: 0, campaigns_not_synced: 0 };
    const moved = "1 campaign(s) lost their GoPhish number: in GoPhish it belongs to another campaign now, which has a "
      + "record of its own here. The server log says which.";
    expect((await sync({ ...none, campaigns_unlinked: 1 })).line.textContent).toBe(`${SYNCED} ${moved}`);
    cleanup();
    expect((await sync({ ...none, campaigns_unlinked: 1, campaigns_redated: 2, recipients_removed: 3 })).line.textContent)
      .toBe(`${SYNCED} 2 campaign(s) now have the date of their launch in GoPhish - recompute to bring the scores up to date. `
        + `${moved} 3 recipient(s) left out: they were removed from the roster.`);
    cleanup();
    expect((await sync({ ...none, campaigns_unlinked: 0 })).line.textContent).toBe(SYNCED);
  });

  test("recipients only: no word of campaigns", async () => {
    const { line } = await sync({ ...ANSWER, recipients_not_synced: 5, campaigns_not_synced: 0 });
    expect(line.textContent).toBe(`${SYNCED} Not synced: 5 recipient(s) - ${WHY}`);
  });

  test("campaigns only: no word of recipients", async () => {
    const { line } = await sync({ ...ANSWER, recipients_not_synced: 0, campaigns_not_synced: 2 });
    expect(line.textContent).toBe(`${SYNCED} Not synced: 2 campaign(s) - ${WHY_CAMPAIGN}`);
  });

  test("both 0: the line as before, nothing new", async () => {
    const { line } = await sync({ ...ANSWER, recipients_not_synced: 0, campaigns_not_synced: 0 });
    expect(line.textContent).toBe(SYNCED);
  });

  test("an older server sends neither count: the line as before, nothing new", async () => {
    const { recipients_not_synced: _r, campaigns_not_synced: _c, ...older } = ANSWER;
    const { line } = await sync({ ...older, details: [{ gophish_id: "17", name: "Invoice lure", events_ingested: 12,
                                                        stats: {} }] });
    expect(line.textContent).toBe(SYNCED);
  });

  test("it stays: the panel's other read leaves it, and it is no alert", async () => {
    const { line, alert, user, server } = await sync(ANSWER);
    await user.click(screen.getByRole("button", { name: "Campaigns" }));
    await waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(2));
    await waitFor(() => expect(screen.getByRole("button", { name: "Campaigns" })).not.toHaveAttribute("aria-disabled"));
    expect(line.textContent).toBe(`${SYNCED} Not synced: 2 recipient(s) and 1 campaign(s) - ${WHY_CAMPAIGN}`);
    expect(alert.textContent).toBe("");
  });
});

describe("the sync's answer is checked as a change's is (C-4, N1131): one it cannot read is said as made", () => {
  const OTHER = [
    ["a count of what was not synced as text", { ...ANSWER, recipients_not_synced: "2" }],
    ["a count of what was not synced below 0", { ...ANSWER, campaigns_not_synced: -1 }],
    ["a count of what was not synced not whole", { ...ANSWER, recipients_not_synced: 1.5 }],
    ["the campaigns that kept their date as text", { ...ANSWER, campaigns_date_kept: "1" }],
    ["the campaigns that lost their number not whole", { ...ANSWER, campaigns_unlinked: 0.5 }],
    ["the people removed below 0", { ...ANSWER, recipients_removed: -3 }],
    ["the campaigns synced as text", { ...ANSWER, campaigns_synced: "3" }],
    ["the events ingested left out", (({ events_ingested: _e, ...rest }) => rest)(ANSWER)],
    ["the events ingested below 0", { ...ANSWER, events_ingested: -3 }],
    ["the events already known as null", { ...ANSWER, skipped_existing: null }],
    ["a list", [ANSWER]],
    ["nothing (null)", null],
  ];
  test.each(OTHER)("%s: said as made in the status line, the campaigns read again - nothing drawn from it",
    async (_, answer) => {
      const { line, alert, server } = await sync(answer);
      expect(line.textContent).toBe(UNREAD);
      expect(alert.textContent).toBe("");
      expect(server.sent(CAMPAIGNS)).toHaveLength(1);
    });

  test("an answer that is no JSON (a proxy's page): said as made, never \"try again\"", async () => {
    const { line, alert, server } = await sync(ANSWER, { page: true });
    expect(line.textContent).toBe(UNREAD);
    expect(alert.textContent).toBe("");
    expect(server.sent(CAMPAIGNS)).toHaveLength(1);
  });

  test("a refusal made nothing: said in the alert as before - never as made, and nothing read again", async () => {
    const server = fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
      [SYNC]: { status: 409, body: { detail: "GoPhish refused it in this test." } } });
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^connected to/);
    const [line] = screen.getAllByRole("status");
    const [alert] = screen.getAllByRole("alert");
    await user.click(screen.getByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(alert.textContent).toBe("GoPhish refused it in this test."));
    expect(line.textContent).toBe("");
    expect(server.sent(CAMPAIGNS)).toHaveLength(0);
  });
});
