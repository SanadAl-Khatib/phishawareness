// Phase 8's fix round, R-9: a super administrator's address where the list of organisations cannot settle it - four
// edges, one cause (the address's organisation judged against a list that is not there, or not judged at all):
// (a) the list not read yet, or its read failed: an address with another organisation is not "not on your list" - it
//     waits for the list, as at the sign-in (a "Try again" that reads it opens it);
// (b) the list's read failed: a move to a view that needs no organisation (To review, Account, Organisations) is
//     written to the address and is an entry of its own - Back stays in the console;
// (c) the remembered organisation gone from the list: an address naming it is said to be not on the list;
// (d) an organisation refused at the list's arrival takes the address's settings with it - People opens its own saved
//     view, which stays as it was.
// Only fetch is replaced (the history is jsdom's).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, sections, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test" };
const ALONE = "The organisation in the address is not on your list.";
const h1 = () => screen.getByRole("heading", { level: 1 });
const picked = () => screen.getByLabelText("Organisation");
const seen = (text) => screen.queryByText(text, { selector: ".main .banner" });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 50); }); });
const typed = (hash) => act(async () => { window.location.hash = hash; });
const traverse = (go) => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  go();
  await moved;
});

beforeEach(() => window.history.pushState(null, "", "/"));
function owner(hash, organisations, remembered = "t1") {
  window.history.replaceState(null, "", `/${hash}`);
  localStorage.setItem("phish_org", remembered);
  signIn(OWNER);
  const server = fakeServer({ ...OF("t1"), ...OF("t2"), "GET /api/v1/review": NOT_HERE,
                              "GET /api/v1/organisations": organisations });
  render(<App />);
  return { server, user: userEvent.setup() };
}

describe("an address's organisation waits for the list (R-9 a)", () => {
  test("the list not read yet: another organisation in an address typed in is not refused - it opens once the list "
       + "comes", async () => {
    const list = deferred();
    owner("#/overview", () => list.promise);
    await screen.findByRole("banner");
    await typed("#/trends?org=t2");
    await settle();
    expect(seen(ALONE)).toBeNull();
    expect(window.location.hash).toBe("#/trends?org=t2");                  // left as it is, until the list says
    await act(async () => { list.resolve({ body: LIST }); });
    await waitFor(() => expect(picked()).toHaveValue("t2"));
    expect(h1()).toHaveTextContent("Trends");
    expect(window.location.hash).toBe("#/trends?org=t2");
  });

  test("the list's read failed: not refused either - \"Try again\" reads it, and that opens it", async () => {
    const { server, user } = owner("#/overview", NOT_HERE);
    await screen.findByRole("button", { name: "Try again" });
    await typed("#/trends?org=t2");
    await settle();
    expect(seen(ALONE)).toBeNull();
    server.on("GET /api/v1/organisations", { body: LIST });
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(picked()).toHaveValue("t2"));
    expect(h1()).toHaveTextContent("Trends");
  });
});

describe("with the list's read failed, the address follows the views that need no organisation (R-9 b)", () => {
  test("To review is written - an entry of its own - and Back stays in the console", async () => {
    const { user } = owner("#/people?org=t1", NOT_HERE);
    await screen.findByRole("button", { name: "Try again" });
    const entries = window.history.length;
    await user.click(within(sections()).getByRole("link", { name: "To review" }));
    expect(window.location.hash).toBe("#/review");
    expect(window.history.length).toBe(entries + 1);
    await traverse(() => window.history.back());
    await settle();
    expect(window.location.hash).toBe("#/people?org=t1");                   // the page's own address, waiting
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(h1()).toHaveTextContent("Organisations");
  });
});

describe("the remembered organisation gone (R-9 c)", () => {
  test("an address naming it is said to be not on the list", async () => {
    owner("#/people?org=t7", { body: LIST }, "t7");
    await waitFor(() => expect(seen(ALONE)).toBeInTheDocument());
    expect(h1()).toHaveTextContent("Organisations");
  });
});

describe("an organisation refused at the list's arrival takes its address's settings with it (R-9 d)", () => {
  test("People opens the open organisation's own saved view - and that view stays as it was", async () => {
    localStorage.setItem("phish_people_view_t1", JSON.stringify({ dept: "IT" }));
    owner("#/people?org=t9&band=High", { body: LIST });
    await waitFor(() => expect(seen("The organisation in the address is not on your list - showing Contoso."))
      .toBeInTheDocument());
    await waitFor(() => expect(window.location.hash).toBe("#/people?org=t1&dept=IT"));
    expect(h1()).toHaveTextContent("People");
    expect(JSON.parse(localStorage.getItem("phish_people_view_t1"))).toEqual({ dept: "IT" });
  });
});
