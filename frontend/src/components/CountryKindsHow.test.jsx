// How an entry from outside the trusted countries came about is said in words of its own (Phase 7b, the browser
// check's W1 - N508). The two country kinds carry `how` (GET /api/v1/review entries, GET /api/v1/security events):
// "sign_in" - the sign-in's own check; "session" - a running session's request from outside (it did not sign in
// there); "late" - the lookup service's answer came after the registry files had let the sign-in or request
// through (a sign-in that was not stopped). Before, every one read as a sign-in - "Signed in from outside ..." or
// "Stopped: a sign-in from outside ...". The words follow the emails' (backend sign_in_watch.py RUNNING_*); null
// and "sign_in" keep today's. Only fetch is replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import SecurityPanel from "./SecurityPanel.jsx";
import { fakeServer, signIn } from "../test/server.js";

const FR = { code: "FR", name: "France (FR)" };
const COUNTRY = { files: FR, lookup: null, outside: [FR] };
const REVIEW = [
  ["outside_country", "sign_in", "Signed in from outside the trusted countries"],
  ["outside_country", null, "Signed in from outside the trusted countries"],
  ["outside_country", "session", "A signed-in account was used from outside the trusted countries"],
  ["outside_country", "late", "Let in by the registry files, then placed outside the trusted countries by the lookup "
    + "service"],
  ["blocked_country", "sign_in", "Stopped: a sign-in from outside the trusted countries"],
  ["blocked_country", null, "Stopped: a sign-in from outside the trusted countries"],
  ["blocked_country", "session", "A signed-in account was refused on a network outside the trusted countries"],
  ["blocked_country", "late", "Let in by the registry files, then refused - the lookup service placed it outside "
    + "the trusted countries"],
];

describe("To review", () => {
  const entry = (kind, how) => ({ id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
    kind, how, high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24", at: "2026-11-18T08:15:00Z",
    count: 1, reviewed_at: null, reviewed_by: null, note: null, country: COUNTRY, allowances: [], time_zone: null });

  test.each(REVIEW)("%s, how %s: %s", async (kind, how, said) => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    fakeServer({ "GET /api/v1/review": { body: { entries: [entry(kind, how)] } } });
    render(<ReviewList role="org_admin" />);
    const row = (await screen.findByText("ana@example.test")).closest("li");
    expect(row.querySelector(".sec-what > span")).toHaveTextContent(new RegExp(`^${said.replace(/[()]/g, "\\$&")}$`));
  });

  test("Allow until's question says it too", async () => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    fakeServer({ "GET /api/v1/review": { body: { entries: [entry("blocked_country", "late")] } } });
    render(<ReviewList role="org_admin" />);
    await userEvent.setup().click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Allow until" }));
    expect(screen.getByRole("dialog")).toHaveAccessibleDescription(
      /^Let in by the registry files, then refused - the lookup service placed it outside the trusted countries - /);
  });
});

describe("the Security panel", () => {
  const event = (kind, how) => ({ kind, how, app: "console", browser: "Firefox", network: "3.200.1.0/24",
    at: "2026-11-18T08:15:00Z", count: 1, waiting: false, country: COUNTRY });
  const OWN = [
    ["outside_country", "sign_in", "Signed in from outside the countries your organisation trusts"],
    ["outside_country", "session", "Your signed-in account was used from outside the countries your organisation "
      + "trusts"],
    ["outside_country", "late", "Let in by the registry files, then placed outside the countries your organisation "
      + "trusts by the lookup service"],
    ["blocked_country", "sign_in", "Stopped: a sign-in from outside the countries your organisation trusts"],
    ["blocked_country", "session", "Your signed-in account was refused on a network outside the countries your "
      + "organisation trusts"],
    ["blocked_country", "late", "Let in by the registry files, then refused - the lookup service placed it outside "
      + "the countries your organisation trusts"],
  ];

  test.each(OWN)("%s, how %s: %s", async (kind, how, said) => {
    signIn({ email: "op@example.test", role: "operator" });
    const now = new Date().toISOString();
    fakeServer({ "GET /api/v1/security": { body: { sessions: [{ id: "s-this", app: "console", this_one: true,
      browser: null, network: null, signed_in_at: now, last_seen_at: now }], unfinished: [], devices: [],
      sign_ins: [], events: [event(kind, how)], wrong_passwords: [] } } });
    render(<SecurityPanel role="operator" />);
    expect(await screen.findByText(said)).toBeInTheDocument();
  });
});
