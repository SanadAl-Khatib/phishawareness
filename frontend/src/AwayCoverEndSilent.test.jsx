// Phase 8, G1a - the manager's reading F58-1 (low): a refusal that ends this tab's account says nothing on the cover.
// The cover says "could not be checked" only for no answer at all, an answer that cannot be used, or Block. Another
// account's 409 reaches the session watch as the 409 itself once this tab has already stopped for that account (api.js
// call(): a late answer after `generation` moved - here, another read's 409 came first); the "another account" screen
// is then on its way, and the cover's words and its button must not change before it takes the page's place - a screen
// reader would read untrue words. Only fetch is replaced; the page's leaving and return are `pagehide` / `pageshow`.
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "./App.jsx";
import { getSummary } from "./api.js";
import { COVER_ASKING, installAway, isCovered, screenReplaced } from "./away.js";
import { deferred, fakeServer, signIn } from "./test/server.js";

installAway();
const D = "/api/v1/tenants/t1/dashboard";
const SESSION = "GET /api/v1/auth/session";
const SUMMARY = `GET ${D}/summary`;
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };
const ANOTHER = { status: 409, body: { detail: "This browser is signed in to another account.", code: "other_account" } };
const page = (type) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: true });
  return e;
};
afterEach(() => screenReplaced());

// every state the cover's words and button take from the return until the next screen is drawn
function watchCover() {
  const cover = document.querySelector(".away-cover");
  const text = cover.querySelector("[role=status]");
  const button = cover.querySelector("button");
  const seen = [];
  const observer = new MutationObserver(() => seen.push([text.textContent, button.hidden]));
  observer.observe(cover, { subtree: true, childList: true, characterData: true, attributes: true });
  return { seen, stop: () => observer.disconnect(), now: () => [text.textContent, button.hidden] };
}
// what the cover may say meanwhile: its checking sentence - or nothing, while a return's line is emptied for 100 ms
// before it is written again (B8b-LN2-2) - and no button
const checkingOnly = ([words, hidden]) => (words === COVER_ASKING || words === "") && hidden;

test("another account's 409, heard after this tab has stopped for it: the cover's words and button never change "
  + "before that screen takes the page's place", async () => {
  window.history.replaceState(null, "", "/#/");
  signIn(ANA);
  const server = fakeServer({ [SUMMARY]: { body: SCORES }, [`GET ${D}/departments`]: { body: [] },
    [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: [] },
    "GET /api/v1/setup/status": { body: { needed: false } } });
  render(<App />);
  await screen.findByText("Employees scored");
  await act(async () => { window.dispatchEvent(page("pagehide")); });
  const question = deferred();
  server.on(SESSION, () => question.promise);
  await act(async () => { window.dispatchEvent(page("pageshow")); });
  const read = deferred();
  server.on(SUMMARY, () => read.promise);
  const late = getSummary("t1").catch(() => {});
  const cover = watchCover();
  expect(cover.now()).toEqual(["", true]);      // the return's line, emptied (B8b-LN2-2)
  await act(async () => {
    read.resolve(ANOTHER);                      // this tab stops for the other account first ...
    await late;
    question.resolve(ANOTHER);                  // ... then the session question's own 409 comes
    await new Promise((resolve) => { setTimeout(resolve, 20); });
    expect(cover.seen.every(checkingOnly)).toBe(true);
  });
  expect(await screen.findByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
  await waitFor(() => expect(isCovered()).toBe(false));
  cover.stop();
  expect(cover.seen.every(checkingOnly)).toBe(true);
});

test("an end's 401 at the return: nothing said on the cover before the signed-out screen", async () => {
  window.history.replaceState(null, "", "/#/");
  signIn(ANA);
  const server = fakeServer({ [SUMMARY]: { body: SCORES }, [`GET ${D}/departments`]: { body: [] },
    [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: [] },
    "GET /api/v1/setup/status": { body: { needed: false } } });
  render(<App />);
  await screen.findByText("Employees scored");
  await act(async () => { window.dispatchEvent(page("pagehide")); });
  server.on(SESSION, { status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } });
  const cover = watchCover();
  await act(async () => { window.dispatchEvent(page("pageshow")); });
  expect(await screen.findByRole("heading", { name: "You are signed out" })).toBeInTheDocument();
  cover.stop();
  expect(cover.seen.every(checkingOnly)).toBe(true);
  expect(cover.seen.length).toBeGreaterThan(0);
  expect(isCovered()).toBe(false);
});
