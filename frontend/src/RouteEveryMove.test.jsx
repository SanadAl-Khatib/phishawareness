// Phase 8, the small re-review's R56-1 (the React review; the code review's C-6 is its walk) with the manager's call
// N1803: R-1 undoes a move refused under a dialog by sending the browser to the entry shown - `go(shown - at)`. That
// is right only while every entry's place is its true place, and three ways it was not: an entry with no place BEFORE
// the one shown (an older build's, or one made while the console did not show) was undone by one step further back -
// out of the console, or into a loop; a move between two entries with the same address was never heard (no hashchange);
// and Back, Forward or an address typed while the console did not show were not counted. Now every move is heard -
// popstate too, signed in or not, from the page's start - and an entry whose side the console cannot know is never
// undone by a guess: the shown address is written over that ONE entry, and the dialog stays. Only fetch is replaced
// (the history is jsdom's own, as a browser's).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, inMinutes, sections, signIn, signInSteps, typeCode } from "./test/server.js";
import { noExplanation } from "./test/explanation.js";  // Phase 9c (C4): the drawer's explanation read

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2 };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const ROUTES = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: [ROW] },
  [`GET ${D}/employees/e1`]: NOT_HERE, [`GET ${D}/employees/e1/trend`]: NOT_HERE, ...noExplanation("t1", "e1"),
  "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
  "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
  "GET /api/v1/setup/status": { body: { needed: false } },
  ...signInSteps({ ...ANA, signed_in_until: inMinutes(480) }) };
const h1 = () => screen.getByRole("heading", { level: 1 });
const tab = (name) => within(sections()).getByRole("link", { name });
const traverse = (move) => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  move();
  await moved;
});
const back = () => traverse(() => window.history.back());
const forward = () => traverse(() => window.history.forward());
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const typed = async (hash) => {
  await act(async () => { window.location.hash = hash; });
  await settle();
};

let go;
beforeEach(() => {
  window.history.pushState(null, "", "/");
  go = vi.spyOn(window.history, "go");
});
afterEach(() => go.mockRestore());

// the console signed in on `hash`
async function signedInOn(hash) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(ANA);
  fakeServer(ROUTES);
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}
// the console's sign-in card, filled in and sent
async function signInHere(user) {
  const email = await screen.findByLabelText("Email");
  await user.clear(email);
  await user.type(email, ANA.email);
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  await screen.findByRole("banner");
}
async function signOut(user) {
  await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
  await screen.findByRole("heading", { name: "Sign in" });
}
const openSearch = async (user) => {
  await user.click(screen.getByRole("button", { name: /^Search/ }));
  await screen.findByRole("dialog", { name: "Search the console" });
};
const openDrawer = async (user) => {
  await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
  await screen.findByRole("dialog");
};
const closeDialog = async (user) => {
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
};

describe("an entry whose side the console cannot know is never undone by a guess (R56-1 1, N1803)", () => {
  test("a tab reloaded into this build - its older entries carry no place: Back under the search writes the shown "
    + "address over the one entry it reached; nothing else moves, the console is not left", async () => {
    window.history.pushState(null, "", "/#/overview");
    window.history.pushState(null, "", "/#/people");
    window.history.pushState(null, "", "/#/trends");
    const user = await signedInOn("#/trends");
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await openSearch(user);
    await typed("#/overview");                           // an address typed under it: one step back, kept forward
    expect(go.mock.calls).toEqual([[-1]]);
    await back();
    await settle();
    expect(go.mock.calls).toEqual([[-1]]);
    expect(window.location.hash).toBe("#/trends");
    expect(h1()).toHaveTextContent("Trends");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
  });

  test("a jump of two steps from the console's own newest entry onto an older one: put back as well", async () => {
    window.history.pushState(null, "", "/#/people");
    window.history.pushState(null, "", "/#/overview");
    const user = await signedInOn("#/overview");
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await user.click(tab("Trends"));
    await waitFor(() => expect(window.location.hash).toBe("#/trends"));
    await openSearch(user);
    await traverse(() => window.history.go(-2));
    await settle();
    expect(go.mock.calls).toEqual([[-2]]);
    expect(window.location.hash).toBe("#/trends");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
  });

  test("without a dialog, Back onto such an entry opens its page; Forward again, the search open, Back: put back - "
    + "nothing is counted across it", async () => {
    window.history.pushState(null, "", "/#/people");
    window.history.pushState(null, "", "/#/trends");
    const user = await signedInOn("#/trends");
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await back();
    await waitFor(() => expect(h1()).toHaveTextContent("People"));
    await forward();
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await openSearch(user);
    await back();
    await settle();
    expect(go).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("#/trends");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
  });

  test("an entry of another numbering - one this build stamped beyond such an entry - is not counted from either",
    async () => {
      window.history.pushState({ at: 7, run: "an-earlier-page" }, "", "/#/overview");
      window.history.pushState(null, "", "/#/trends");
      const user = await signedInOn("#/trends");
      await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
      await openSearch(user);
      await back();
      await settle();
      expect(go).not.toHaveBeenCalled();
      expect(window.location.hash).toBe("#/trends");
      expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
    });
});

describe("every move is heard - signed in or not, popstate too - so every entry is numbered as it is made (R56-1)",
  () => {
    test("C56-6: signed out on the page's first entry, an address pasted, signed in: Back under a person's drawer is "
      + "undone - one step forward, the console not left", async () => {
      fakeServer(ROUTES);
      render(<App />);
      const user = userEvent.setup();
      await screen.findByRole("heading", { name: "Sign in" });
      await typed("#/people");
      await signInHere(user);
      await waitFor(() => expect(h1()).toHaveTextContent("People"));
      await openDrawer(user);
      await back();
      await settle();
      expect(go.mock.calls).toEqual([[1]]);
      expect(window.location.hash).toBe("#/people");
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    test("two addresses typed while signed out: signed in, the search open, Back is undone in one step - no loop",
      async () => {
        const user = await signedInOn("#/overview");
        await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
        await signOut(user);
        await typed("#/people");
        await typed("#/trends");
        await signInHere(user);
        await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
        await openSearch(user);
        await back();
        await settle();
        await settle();
        expect(go.mock.calls).toEqual([[1]]);
        expect(window.location.hash).toBe("#/trends");
        expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
        await closeDialog(user);
        await back();
        await waitFor(() => expect(h1()).toHaveTextContent("People"));
      });

    test("a move between two entries with the same address is heard: Overview, People, Sign out, sign in, Back, "
      + "People, its drawer, Back - undone, and the address is People's", async () => {
      const user = await signedInOn("#/overview");
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      await user.click(tab("People"));
      await waitFor(() => expect(window.location.hash).toBe("#/people"));
      await signOut(user);
      await signInHere(user);
      await waitFor(() => expect(window.location.hash).toBe("#/overview"));
      await back();
      await settle();
      expect(h1()).toHaveTextContent("Overview");
      await user.click(tab("People"));
      await openDrawer(user);
      await back();
      await settle();
      expect(go.mock.calls).toEqual([[1]]);
      expect(window.location.hash).toBe("#/people");
      await closeDialog(user);
      expect(window.location.hash).toBe("#/people");
      expect(h1()).toHaveTextContent("People");
    });

    test("Back while signed out is counted, and an address typed then is numbered from where the browser is",
      async () => {
        const user = await signedInOn("#/overview");
        await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
        await user.click(tab("People"));
        await user.click(tab("Trends"));
        await waitFor(() => expect(window.location.hash).toBe("#/trends"));
        await signOut(user);
        await back();
        await settle();
        await back();
        await settle();
        expect(window.location.hash).toBe("#/overview");
        await typed("#/people");
        await signInHere(user);
        await waitFor(() => expect(h1()).toHaveTextContent("People"));
        await openDrawer(user);
        await back();
        await settle();
        expect(go.mock.calls).toEqual([[1]]);
        expect(window.location.hash).toBe("#/people");
        expect(screen.getByRole("dialog")).toBeInTheDocument();
      });

    test("a link pasted into the open console: its entry is counted - Cancel, then Back under the search is undone in "
      + "one step", async () => {
      const user = await signedInOn("#/overview");
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      fakeServer({ ...ROUTES, "POST /api/v1/account/link/inspect": { body: { purpose: "invite",
        email: "new.person@example.test", organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } });
      await user.click(tab("Trends"));
      await waitFor(() => expect(window.location.hash).toBe("#/trends"));
      await typed("#link=violet-harbor-ceramic-47");
      await screen.findByLabelText("New password");
      await user.click(screen.getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
      await waitFor(() => expect(window.location.hash).toBe("#/trends"));
      await openSearch(user);
      await back();
      await settle();
      expect(go.mock.calls).toEqual([[1]]);
      expect(window.location.hash).toBe("#/trends");
    });

    test("an address typed under the search keeps its place: closed, Forward opens it; the search open again, Back "
      + "is undone in one step (N1710)", async () => {
      const user = await signedInOn("#/overview");
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      await openSearch(user);
      await typed("#/trends");
      expect(window.location.hash).toBe("#/overview");
      await closeDialog(user);
      await forward();
      await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
      go.mockClear();
      await openSearch(user);
      await back();
      await settle();
      expect(go.mock.calls).toEqual([[1]]);
      expect(window.location.hash).toBe("#/trends");
    });
  });

// B6-1 (the sixth browser look, low; the manager's N2105; my N2183): a link's page takes over the whole console (N1905) -
// what a view held is gone when it comes back, but the search lives above the views and came back in front, the words
// typed in it lost. The rule: no dialog comes back with what was typed in it lost - back as it was, or closed.
describe("an account link pasted while a dialog is open: no dialog comes back with what was typed in it lost (B6-1)",
  () => {
    const LINK = { "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
      organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } };
    const linkCancelled = async (user) => {
      await typed("#link=violet-harbor-ceramic-47");
      await screen.findByLabelText("New password");
      await user.click(screen.getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(h1()).toHaveTextContent("People"));
    };

    test("the search, words typed in it: the link's page takes over and the search closes - Cancel, the console is "
      + "back with no dialog in front", async () => {
      const user = await signedInOn("#/people");
      fakeServer({ ...ROUTES, ...LINK });
      await openSearch(user);
      await user.type(within(screen.getByRole("dialog")).getByRole("combobox"), "link test");
      await linkCancelled(user);
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    test("a person's drawer (nothing is typed in it): Cancel - back as it was, the same person, as before", async () => {
      const user = await signedInOn("#/people");
      fakeServer({ ...ROUTES, ...LINK });
      await openDrawer(user);
      await linkCancelled(user);
      expect(screen.getByRole("dialog")).toHaveTextContent("Ana Lima");
      expect(screen.getByRole("dialog")).toContainElement(document.activeElement);   // the drawer keeps its own focus
    });

    // the eighth look's B8-LB-1: with nothing open, the focus was left on the page body
    test("B8-LB-1: nothing open - Cancel, or a damaged link's \"Go to sign in\": the focus on the view's name, as the "
      + "console's other screens give it", async () => {
      const user = await signedInOn("#/people");
      fakeServer({ ...ROUTES, ...LINK });
      await linkCancelled(user);
      await waitFor(() => expect(h1()).toHaveFocus());
      await typed("#link=not!a!token");
      await user.click(await screen.findByRole("button", { name: "Go to sign in" }));
      await waitFor(() => expect(h1()).toHaveTextContent("People"));
      await waitFor(() => expect(h1()).toHaveFocus());
    });
  });
