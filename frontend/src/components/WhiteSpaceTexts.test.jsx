// A server text of only white space is no text, wherever the console reads one (Phase 7b, review FX117 - FX108's
// rule taken to api.js textOrNull). It took any non-empty text as given, so a text of spaces was said as it was: the
// signed-out screen's line (an ended session's `detail`), the outside line (`outside_country`), the code to go on's
// question (`confirm_again`), and a refusal's `second_name` - the setting's lookup refusal would have said "places
// your own address now in    ". Now each falls back as for no text: the console's own words, or the refusal's
// other fields read as absent. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import App from "../App.jsx";
import { getSummary, pendingQuestion, saveSignInCountries } from "../api.js";
import { fakeServer, signIn } from "../test/server.js";

const never = () => new Promise(() => {});
const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
const OUTSIDE_SENTENCE = "This network is outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told.";
const CONFIRM_SENTENCE = "This sign-in is being used from a network it has not used before. Type the code from "
  + "your authenticator app to go on.";

test("an ended session whose words are only spaces: the signed-out screen says its own", async () => {
  signIn({});
  fakeServer({
    [SUMMARY]: [{ status: 401, body: { code: "idle", detail: "   " } }, never],
    "GET /api/v1/tenants/t1/dashboard/departments": never,
    "GET /api/v1/tenants/t1/dashboard/campaigns": never,
    "GET /api/v1/tenants/t1/dashboard/trend": never,
    "GET /api/v1/setup/status": { body: { needed: false } } });
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Signed out after inactivity" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("status"))
    .toHaveTextContent("You were signed out after a while without activity. Sign in again."));
});

test("an outside refusal whose words are only spaces: the console's own sentence", async () => {
  signIn({});
  fakeServer({ [SUMMARY]: { status: 401, body: { code: "outside_country", detail: "  \n " } } });
  const refused = await getSummary("t1").catch((ex) => ex);
  expect([refused.status, refused.code, refused.message]).toEqual([401, "outside_country", OUTSIDE_SENTENCE]);
});

test("a text with words is taken as it was sent, spaces round it and all", async () => {
  signIn({});
  fakeServer({ [SUMMARY]: { status: 401, body: { code: "outside_country", detail: "  Outside, said so.  " } } });
  expect((await getSummary("t1").catch((ex) => ex)).message).toBe("  Outside, said so.  ");
});

test("the code to go on asked with words of only spaces: the console's own question", async () => {
  signIn({});
  fakeServer({ [SUMMARY]: { status: 401, body: { code: "confirm_again", detail: " " } } });
  getSummary("t1").catch(() => {});                          // it waits for the code; the test's end lets it go
  await vi.waitFor(() => expect(pendingQuestion()?.sentence).toBe(CONFIRM_SENTENCE));
});

test("a refusal's second name, code and until of only spaces are read as absent", async () => {
  signIn({});
  document.cookie = "pa_csrf=csrf-1; path=/";
  fakeServer({ "PUT /api/v1/tenants/t1/manage/sign-in-countries": [
    { status: 409, body: { detail: "Your own network is outside them.", code: "own_network_outside_lookup",
                           second_name: "   " } },
    { status: 429, body: { detail: "Too many wrong codes.", code: "  ", until: "\t" } }] });
  const save = () => saveSignInCountries("t1", { mode: "block", countries: ["JO"], time_zone: "Asia/Amman",
                                                 second_source: true, code: "123456" }).catch((ex) => ex);
  const lookup = await save();
  expect([lookup.code, lookup.secondName, lookup.message])
    .toEqual(["own_network_outside_lookup", null, "Your own network is outside them."]);
  const locked = await save();
  expect([locked.status, locked.code, locked.until]).toEqual([429, null, null]);
});
