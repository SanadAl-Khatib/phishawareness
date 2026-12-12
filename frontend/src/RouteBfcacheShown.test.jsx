// Phase 8, the review's R56b-3 (the React review): the console judges an entry with no stamp by the history's length -
// one change since it last looked is an address typed in (R56-1, N1902). A page the browser keeps in its back-forward
// cache comes back with no move heard, while the history's length changed behind it (another site's entry added after
// the console's, its forward entries cut): the first entry with no stamp it then reached - an older build's - was taken
// as an address typed in, and under a dialog undone by `go(-1)`: out of the console (the guess N1803 forbids). Now a
// page shown again from that cache (`pageshow` with `persisted`) reads the length again before any move is judged.
// Only fetch and the history's length - the browser's, changed while the page was away - are replaced; the rest of the
// history is jsdom's.
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const ROUTES = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } };
const h1 = () => screen.getByRole("heading", { level: 1 });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const back = () => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  window.history.back();
  await moved;
});
// the history's length as the browser gives it - one more than jsdom's own once the page has been away
const LENGTH = Object.getOwnPropertyDescriptor(History.prototype, "length").get;
const awayAndBack = () => act(async () => {
  Object.defineProperty(window.history, "length", { configurable: true, get() { return LENGTH.call(this) + 1; } });
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
});

let go;
beforeEach(() => {
  window.history.pushState(null, "", "/");
  go = vi.spyOn(window.history, "go");
});
afterEach(() => {
  go.mockRestore();
  delete window.history.length;
});

describe("a page given back by the back-forward cache reads the history's length again (R56b-3)", () => {
  test("Back under the search onto an older build's entry - no stamp - writes the shown address over it: no go(), "
    + "the console is not left", async () => {
    window.history.pushState(null, "", "/#/people");          // an older build's entry: no stamp
    window.history.pushState(null, "", "/#/trends");          // the page's
    signIn(ANA);
    fakeServer(ROUTES);
    render(<App />);
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    const user = userEvent.setup();
    await awayAndBack();                                       // a link to another site, then Back to the console
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    await screen.findByRole("dialog", { name: "Search the console" });
    await back();
    await settle();
    expect(go).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("#/trends");
    expect(h1()).toHaveTextContent("Trends");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
  });
});
