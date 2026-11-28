// After a dialog closed, the list is read again - and a re-read that FAILS is said too (Phase 7b, review FX110; N726,
// N727). Before, the review list kept drawing the list it had before the change as if it were current, and after a
// refusal said in the page (onGone - not there any more; onUnread - a yes it could not read) its alert line held
// that sentence only: `err || loadErr` hid that the list could not be loaded. The Security panel did the same after
// Forget (its dialog) and End. Now a failed read takes the stale list away (Try again stays), and the page says
// both: what happened - a success in the status line, a refusal in the alert line - and "Could not load ...". The
// alert line takes its words once. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import SecurityPanel from "./SecurityPanel.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";

const BUSY = "The database is busy - try again in a moment.";
const FAILED_READ = { status: 503, body: { detail: BUSY } };

// every text an element takes, in turn (empty ones left out) - what its live region announces
function watch(el) {
  const seen = [];
  const note = () => { const t = el.textContent; if (t && seen[seen.length - 1] !== t) seen.push(t); };
  const observer = new MutationObserver(note);
  observer.observe(el, { childList: true, characterData: true, subtree: true });
  return { seen, stop: () => observer.disconnect() };
}

describe("the review list: a failed read after a dialog", () => {
  const US = { code: "US", name: "United States (US)" };
  const ALLOWANCE = { id: "a1", scope: "listed", countries: ["US"], until: "2026-11-29T00:00:00Z",
                      granted_by: "boss@example.test" };
  const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
    kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
    at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null, how: "sign_in",
    country: { files: US, lookup: null, outside: [US] }, allowances: [ALLOWANCE], time_zone: null };
  const LIST_FAILED = `Could not load the list: ${BUSY}`;
  const CASES = {
    // [the entry's button, the dialog's button, the answer, what the page says, where]
    "Mark reviewed, done": ["Mark reviewed", "Mark reviewed", { body: { status: "reviewed" } },
                            "Marked as reviewed. It is on the Reviewed list now.", "status"],
    "Allow until, done": ["Allow until", "Allow", { body: { status: "allowed", allowance: ALLOWANCE } },
                          "Allowed. While it lasts, the entry is on the Allowed list - with Remove.", "status"],
    "Remove, done": ["Remove", "Yes, remove it", { body: { status: "removed" } },
                     "Removed. From the next sign-in or request it lets nothing through; the person is told.", "status"],
    "Mark reviewed, not there any more (404)": ["Mark reviewed", "Mark reviewed",
                                                { status: 404, body: { detail: "No such entry waits for your review." } },
                                                "No such entry waits for your review.", "alert"],
    "Remove, not active any more (404)": ["Remove", "Yes, remove it",
                                          { status: 404, body: { detail: "No such allowance is active for an account "
                                            + "you review." } },
                                          "No such allowance is active for an account you review.", "alert"],
    "Allow until, a yes it cannot read": ["Allow until", "Allow", { body: { status: "maybe" } },
                                          "The server's answer could not be read, so this page cannot tell whether "
                                          + "the allowance was given. Look at the Allowed list to see it.", "alert"],
  };
  const PATHS = { "Mark reviewed": "POST /api/v1/review/e1/reviewed", "Allow until": "POST /api/v1/review/e1/allow",
                  Remove: "POST /api/v1/review/allowances/a1/remove" };

  test.each(Object.keys(CASES))("%s: both said, the stale list gone, Try again", async (name) => {
    const [open, press, answer, said, where] = CASES[name];
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ "GET /api/v1/review": [{ body: { entries: [ENTRY] } }, FAILED_READ],
                                [PATHS[open]]: answer });
    render(<ReviewList role="org_admin" />);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: open }));
    const alert = screen.getAllByRole("alert")[0];
    const heard = watch(alert);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: press }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument());
    await waitFor(() => expect(alert).toHaveTextContent(where === "alert" ? `${said} ${LIST_FAILED}` : LIST_FAILED));
    if (where === "status") expect(screen.getAllByRole("status")[0]).toHaveTextContent(said);
    else expect(screen.getAllByRole("status")[0]).toBeEmptyDOMElement();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText("ana@example.test")).toBeNull();               // not the list as it was before
    expect(screen.queryByRole("heading", { level: 3 })).toBeNull();
    expect(server.sent("GET /api/v1/review")).toHaveLength(2);
    heard.stop();
    expect(heard.seen).toEqual([alert.textContent]);                         // the alert line's words, once
  });
});

describe("the Security panel: a failed read after Forget or End", () => {
  const HERE = { id: "s-here", app: "console", this_one: true, browser: "Firefox", network: "203.0.113.0/24",
                 signed_in_at: "2026-10-28T08:15:00Z", last_seen_at: "2026-10-28T09:40:00Z" };
  const OTHER = { id: "s-portal", app: "portal_admin", this_one: false, browser: "Chrome", network: "198.51.100.0/24",
                  signed_in_at: "2026-09-02T07:05:00Z", last_seen_at: "2026-10-28T08:15:00Z" };
  const DEVICE = { id: "d1", app: "console", browser: "Firefox", network: "203.0.113.0/24",
                   first_seen_at: "2026-09-02T07:05:00Z", last_seen_at: "2026-10-28T09:40:00Z" };
  const LISTS = { sessions: [HERE, OTHER], unfinished: [], devices: [DEVICE], sign_ins: [], events: [],
                  wrong_passwords: [] };
  const GONE = "No such sign-in or device of yours is still there.";
  const PANEL_FAILED = `Could not load your sign-ins: ${BUSY}`;
  const CASES = {
    // [the region, the row's button, the dialog's button (none: no dialog), the path, the answer, said, where]
    "Forget, done": ["Devices", "Forget", "Yes, forget it", "POST /api/v1/security/devices/d1/forget",
                     { body: { status: "forgotten" } },
                     "That device is forgotten. Its next sign-in counts as a new device.", "status"],
    "Forget, gone already (404)": ["Devices", "Forget", "Yes, forget it", "POST /api/v1/security/devices/d1/forget",
                                   { status: 404, body: { detail: GONE } }, GONE, "alert"],
    "End, done": ["Signed in now", "End", null, "POST /api/v1/security/sessions/s-portal/end",
                  { body: { status: "ended" } }, "That sign-in has ended.", "status"],
    "End, ended meanwhile (404)": ["Signed in now", "End", null, "POST /api/v1/security/sessions/s-portal/end",
                                   { status: 404, body: { detail: GONE } }, GONE, "alert"],
  };

  test.each(Object.keys(CASES))("%s: both said, the stale lists gone, Try again", async (name) => {
    const [regionName, rowButton, yes, path, answer, said, where] = CASES[name];
    signIn({ email: "op@example.test", role: "operator" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ "GET /api/v1/security": [{ body: LISTS }, FAILED_READ], [path]: answer });
    render(<SecurityPanel role="operator" />);
    const user = userEvent.setup();
    const region = await screen.findByRole("region", { name: regionName });
    const alert = screen.getAllByRole("alert")[0];
    const heard = watch(alert);                                    // before End: it asks nothing first
    await user.click(within(region).getByRole("button", { name: rowButton }));
    if (yes) await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: yes }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument());
    await waitFor(() => expect(alert).toHaveTextContent(where === "alert" ? `${said} ${PANEL_FAILED}` : PANEL_FAILED));
    if (where === "status") expect(screen.getAllByRole("status")[0]).toHaveTextContent(said);
    else expect(screen.getAllByRole("status")[0]).toBeEmptyDOMElement();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByRole("region", { name: "Signed in now" })).toBeNull();     // not the lists as they were
    expect(screen.queryByRole("region", { name: "Devices" })).toBeNull();
    expect(server.sent("GET /api/v1/security")).toHaveLength(2);
    heard.stop();
    expect(heard.seen).toEqual([alert.textContent]);
  });

  test("Forget gone already: an older refusal is not left in the alert line while the lists are read again",
    async () => {
      signIn({ email: "op@example.test", role: "operator" });
      document.cookie = "pa_csrf=csrf-1; path=/";
      const held = deferred();
      const server = fakeServer({
        "GET /api/v1/security": [{ body: LISTS }, () => held.promise.then(() => ({ body: LISTS }))],
        "POST /api/v1/security/sessions/s-portal/end": { status: 500, body: { detail: "Something broke." } },
        "POST /api/v1/security/devices/d1/forget": { status: 404, body: { detail: GONE } } });
      render(<SecurityPanel role="operator" />);
      const user = userEvent.setup();
      await user.click(within(await screen.findByRole("region", { name: "Signed in now" }))
        .getByRole("button", { name: "End" }));
      const alert = screen.getAllByRole("alert")[0];
      await waitFor(() => expect(alert).toHaveTextContent("Something broke."));
      await user.click(within(screen.getByRole("region", { name: "Devices" })).getByRole("button", { name: "Forget" }));
      await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, forget it" }));
      await waitFor(() => expect(server.sent("GET /api/v1/security")).toHaveLength(2));
      expect(alert).toBeEmptyDOMElement();                                     // while the lists are read again
      held.resolve();
      await waitFor(() => expect(alert).toHaveTextContent(GONE));
    });
});
