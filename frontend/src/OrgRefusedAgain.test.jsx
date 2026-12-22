// Phase 8, chat 53's known point (chat58 item 4): a super administrator's address that names an organisation not on
// their list is refused - seen in the notice line, said once by its alert region. A SECOND such address in a row set
// the same sentence again, so the region did not change and nothing was heard. Now the region is emptied a moment and
// filled again - heard again - while the line on screen stays as it is (the same line, its Dismiss with it). Only
// fetch is replaced (the history is jsdom's own).
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const REFUSED = "The organisation in the address is not on your list - showing Contoso.";
const typed = (hash) => act(async () => { window.location.hash = hash; });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 50); }); });
const line = () => screen.queryByText(REFUSED, { selector: ".main .banner" });
const regions = () => [...document.querySelectorAll('[role="alert"]')].filter((el) => !el.closest(".shell"));

beforeEach(() => window.history.pushState(null, "", "/"));

test("a second refused organisation address in a row is said again - the line on screen stays as it is", async () => {
  window.history.replaceState(null, "", "/#/people?org=t9");
  localStorage.setItem("phish_org", "t1");
  signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
  fakeServer({ ...OF("t1"), ...OF("t2"), "GET /api/v1/review": NOT_HERE, "GET /api/v1/organisations": { body: LIST } });
  render(<App />);
  // N2415 (the fronts' F59r-8): 5 s, not the default 1 s - a whole App render under a loaded full job took longer
  await waitFor(() => expect(line()).toBeInTheDocument(), { timeout: 5000 });
  const region = regions().find((el) => el.textContent === REFUSED);
  expect(region).toBeTruthy();
  const shown = line();
  const said = [];
  const observer = new MutationObserver(() => said.push(region.textContent));
  observer.observe(region, { childList: true, characterData: true, subtree: true });
  const seen = [];                                                    // the line on screen: never changed
  const looking = new MutationObserver(() => seen.push(shown.textContent));
  looking.observe(shown, { childList: true, characterData: true, subtree: true });
  await typed("#/trends?org=t8");
  await settle();
  await waitFor(() => expect(said.slice(-1)).toEqual([REFUSED]), { timeout: 5000 });
  observer.disconnect();
  looking.disconnect();
  expect(seen).toEqual([]);
  expect(said).toContain("");                                         // emptied a moment, then said again
  expect(said.filter((text) => text === REFUSED).length).toBeGreaterThanOrEqual(1);
  expect(line()).toBe(shown);                                         // on screen: the same line, never taken away
  expect(shown.isConnected).toBe(true);
  expect(regions().filter((el) => el.textContent === REFUSED)).toHaveLength(1);    // one region says it
  // a limit of its own: its two waits may take 5 s each on a busy PC, and the runner's own limit is 5 s for the whole
  // test (chat 71: hit under load) - what is waited for, and said, is the same
}, 20_000);
