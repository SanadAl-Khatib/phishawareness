// No broken field of an answer blanks the console where Phase 7b's lists are drawn (Phase 7b, review FX106 - FX90's
// rule completed; N725). The administrators' lists (To review, Reviewed, Allowed) and the Security panel - its events
// and the other lists of the same answer: a field whose reading throws while the page is drawn - an account that is
// no text (an object is no React child), a country's `outside` that is no list, or holds what is no country, a
// country whose code is no text ("Allow until" lists it in its picker), a row of the Security page that is no object
// - made the whole console go blank (it has no error boundary). Each is now no proper answer: the list's or the
// panel's own failed-read line, with Try again. Drawn here under a TEST-ONLY error boundary, so a throw is caught
// and shown rather than taking the test run down. Proper answers are drawn as before. Only fetch is replaced.
import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import SecurityPanel from "./SecurityPanel.jsx";
import { fakeServer, signIn } from "../test/server.js";

class Catch extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error) { this.props.caught.push(error); }
  render() { return this.state.error ? <p>The drawing threw.</p> : this.props.children; }
}

const US = { code: "US", name: "United States (US)" };
const entry = (extra = {}) => ({ id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null, how: "sign_in",
  country: { files: US, lookup: null, outside: [US] }, allowances: [], time_zone: null, ...extra });
const outside = (list) => ({ country: { files: US, lookup: null, outside: list } });
const LIST_FAILED = "Could not load the list: The server did not answer properly (200) - try again in a moment.";
const PANEL_FAILED = "Could not load your sign-ins: The server did not answer properly (200) - try again in a "
  + "moment.";

// the review list, its first list (Waiting for review) proper; `broken` answers the list `which` - drawn under the
// test-only boundary
async function reviewList(broken, which = "open") {
  signIn({ email: "admin@example.test", role: "org_admin" });
  fakeServer({ "GET /api/v1/review": (request) => ({ body: { entries: request.query.get("state") === which
    ? broken : [entry({ id: "e9", account: "ben@example.test" })] } }) });
  const caught = [];
  render(<Catch caught={caught}><ReviewList role="org_admin" /></Catch>);
  if (which !== "open") {
    await screen.findByText("ben@example.test");
    await userEvent.setup().click(screen.getByRole("button", { name: { reviewed: "Reviewed", allowed: "Allowed" }[which] }));
  }
  return caught;
}

describe("the review list: a field that would throw while drawn is no proper answer", () => {
  test.each([
    ["an account that is an object", [entry({ account: { email: "ana@example.test" } })]],
    ["an account that is a list holding an object", [entry({ account: [{ email: "ana@example.test" }] })]],
    ["a country's outside that is a text", [entry(outside("US"))]],
    ["a country's outside holding a null", [entry(outside([null]))]],
    ["a country's outside holding a text", [entry(outside(["US"]))]],
    ["an outside country whose code is an object", [entry(outside([{ code: { iso: "US" }, name: "United States (US)" }]))]],
    ["the second entry broken", [entry({ id: "e2", account: "ben@example.test" }), entry({ account: {} })]],
  ])("%s", async (_, entries) => {
    const caught = await reviewList(entries);
    expect(await screen.findByText(LIST_FAILED)).toBeInTheDocument();
    expect(caught).toEqual([]);
    expect(screen.getByRole("heading", { name: "What the sign-in watch noticed" })).toBeInTheDocument();   // RA9
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  test.each([["reviewed", entry({ account: {} })], ["allowed", entry(outside("US"))]])(
    "the %s list too", async (which, broken) => {
      const caught = await reviewList([broken], which);
      expect(await screen.findByText(LIST_FAILED)).toBeInTheDocument();
      expect(caught).toEqual([]);
    });

  test.each([
    ["no country", entry({ country: null })],
    ["a country with no outside field", entry({ country: { files: US, lookup: null } })],
    ["a country with outside null", entry(outside(null))],
    ["a country with no outside country", entry(outside([]))],
    ["no `how` field", (() => { const e = entry(); delete e.how; return e; })()],
  ])("drawn as before: %s", async (_, e) => {
    const caught = await reviewList([e]);
    expect(await screen.findByText("ana@example.test")).toBeInTheDocument();
    expect(screen.queryByText(/Could not load the list/)).toBeNull();
    expect(caught).toEqual([]);
  });
});

// the Security page's answer: six lists - here one changed
const event = (extra = {}) => ({ kind: "blocked_country", app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, waiting: false, how: "sign_in",
  country: { files: US, lookup: null, outside: [US] }, ...extra });
async function securityPanel(lists) {
  signIn({ email: "op@example.test", role: "operator" });
  fakeServer({ "GET /api/v1/security": { body: { sessions: [], unfinished: [], devices: [], sign_ins: [], events: [],
                                                 wrong_passwords: [], ...lists } } });
  const caught = [];
  render(<Catch caught={caught}><SecurityPanel role="operator" /></Catch>);
  return caught;
}

describe("the Security panel: a field that would throw while drawn is no proper answer", () => {
  test.each([
    ["an event that is no object", { events: [null] }],
    ["an event's outside that is a text", { events: [event(outside("US"))] }],
    ["an event's outside holding a null", { events: [event(outside([null]))] }],
    ["a running sign-in that is no object", { sessions: [null] }],
    ["a sign-in waiting for its code that is no object", { unfinished: [null] }],
    ["a device that is no object", { devices: [null] }],
    ["a completed sign-in that is no object", { sign_ins: [null] }],
    ["a wrong-password row that is no object", { wrong_passwords: [null] }],
  ])("%s", async (_, lists) => {
    const caught = await securityPanel(lists);
    expect(await screen.findByText(PANEL_FAILED)).toBeInTheDocument();
    expect(caught).toEqual([]);
    expect(screen.getByRole("heading", { name: "Security" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  test.each([
    ["no country", event({ country: null })],
    ["a country with no outside field", event({ country: { files: US, lookup: null } })],
    ["a country with no outside country", event(outside([]))],
  ])("drawn as before: %s", async (_, e) => {
    const caught = await securityPanel({ events: [e] });
    expect(await screen.findByText(/Stopped: a sign-in from outside the countries your organisation trusts/))
      .toBeInTheDocument();
    expect(screen.queryByText(/Could not load your sign-ins/)).toBeNull();
    expect(caught).toEqual([]);
  });
});
