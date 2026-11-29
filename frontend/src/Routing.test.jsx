// Phase 8, R1b: the console follows its address (route.js) and the address follows the console. The view on show is
// `#/<view>`: a move the person asks for (a section, Account, an organisation opened, "Open two-step sign-in") is a
// new history entry; anything else replaces the current one. Back and Forward - and an address typed in - open what
// they name, as a move does (the focus on the view's name), unless the page is held (the Account view with new
// recovery codes on screen: the address is put back and the panel says why) or a question is open ("Still there?",
// the code to go on: the address is put back, the page stays as it is). A page opened with an address - signed in, or
// after the sign-in - opens on it; a view the person may not open is the Overview. A sign-out empties the address: the
// next sign-in starts on the Overview; a sign-in the server ended keeps it - signing in again goes back there. Never
// an email in the address. Only fetch, the clock's idle end (the session's answer) and window.confirm are replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { LOGIN, accountBlock, deferred, fakeServer, inMinutes, sections, signIn, signInSteps, typeCode }
  from "./test/server.js";
import { rulesFor } from "./test/css.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
  "GET /api/v1/review": NOT_HERE, "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const at = (hash) => window.history.replaceState(null, "", `/${hash}`);
const h1 = () => screen.getByRole("heading", { level: 1 });
const tab = (name) => within(sections()).getByRole("link", { name });
// Back / Forward, as the browser's buttons: the history moves, and its popstate is heard - or, where no entry is there
// to go to, a moment passes (an act() left waiting would hold every later render of the file)
const traverse = (go) => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  go();
  await moved;
});
const back = () => traverse(() => window.history.back());
const forward = () => traverse(() => window.history.forward());
// each test at the end of the history: an entry of its own, none after it (an earlier test's Back left some - and a
// new entry then replaces them, so the history's length would not say whether one was added)
beforeEach(() => window.history.pushState(null, "", "/"));
async function console_(hash = "", profile = ANA, routes = {}) {
  if (hash) at(hash);
  signIn(profile);
  const server = fakeServer({ ...READS, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("the address follows the console", () => {
  test("a move to a section is a new entry in the history - #/people; Back goes back, the focus on the view's name",
    async () => {
      const { user } = await console_();
      await waitFor(() => expect(window.location.hash).toBe("#/overview"));
      const entries = window.history.length;
      await user.click(tab("People"));
      expect(window.location.hash).toBe("#/people");
      expect(window.history.length).toBe(entries + 1);
      await back();
      expect(window.location.hash).toBe("#/overview");
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      expect(h1()).toHaveFocus();
      expect(tab("Overview")).toHaveAttribute("aria-current", "page");
    });

  test("the first view a page opens on replaces the entry - no new one for a view nobody chose", async () => {
    at("");
    const entries = window.history.length;
    await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    expect(window.history.length).toBe(entries);
  });

  test("Account is a move too", async () => {
    const { user } = await console_();
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    expect(window.location.hash).toBe("#/account");
    await user.click(tab("Trends"));
    expect(window.location.hash).toBe("#/trends");
  });

  test("an organisation opened is a move: a new entry, on its Overview", async () => {
    localStorage.setItem("phish_org", "t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
    fakeServer({ ...READS, ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t2/dashboard/${p}`, NOT_HERE])),
      "GET /api/v1/organisations": { body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")] } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await within(sections()).findByRole("link", { name: "Trends" }));
    await waitFor(() => expect(window.location.hash).toBe("#/trends?org=t1"));         // its organisation too (R1b2)
    const entries = window.history.length;
    await user.selectOptions(screen.getByLabelText("Organisation"), "t2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t2"));
    expect(window.history.length).toBe(entries + 1);
  });

  test("the recovery-code note's Open two-step sign-in is a move: a new entry, #/account", async () => {
    const NEXT = { role: "operator", tenant_id: "t1", email: "next@example.test", department_scope: null };
    fakeServer({ ...READS, "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(NEXT),
                 "POST /api/v1/auth/login/code": { body: { ...NEXT, recovery_codes_left: 2 } } });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "next@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user, "abcd-efgh-jklm-npqr");
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    const entries = window.history.length;
    await user.click(await screen.findByRole("button", { name: "Open two-step sign-in" }));
    expect(window.location.hash).toBe("#/account");
    expect(window.history.length).toBe(entries + 1);
  });

  test("Forward goes forward again", async () => {
    const { user } = await console_();
    await user.click(tab("Trends"));
    await back();
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await forward();
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(window.location.hash).toBe("#/trends");
  });
});

describe("the console follows the address", () => {
  test("a page opened signed in on #/trends opens Trends - the address as it was", async () => {
    await console_("#/trends");
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(window.location.hash).toBe("#/trends");
    expect(h1()).not.toHaveFocus();                                   // never on the first draw (N706)
  });

  test("an address typed in opens what it names, as a move does", async () => {
    await console_();
    await act(async () => { window.location.hash = "#/people"; });
    await waitFor(() => expect(h1()).toHaveTextContent("People"));
    expect(h1()).toHaveFocus();
  });

  test("an address for the view on show moves nothing - the focus stays where it is; the address is the console's",
    async () => {
      await console_();
      await waitFor(() => expect(window.location.hash).toBe("#/overview"));
      tab("People").focus();
      await act(async () => { window.location.hash = "#/overview?weeks=8"; });         // another #part, the same view
      await waitFor(() => expect(window.location.hash).toBe("#/overview"));
      expect(tab("People")).toHaveFocus();
      expect(h1()).toHaveTextContent("Overview");
    });

  test("a super administrator's address waits for their organisations: #/people, the list read, then People",
    async () => {
      const list = deferred();
      at("#/people");
      localStorage.setItem("phish_org", "t1");
      signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
      fakeServer({ ...READS, "GET /api/v1/organisations": () => list.promise });
      render(<App />);
      await screen.findByRole("banner");
      await new Promise((resolve) => { setTimeout(resolve, 50); });
      expect(window.location.hash).toBe("#/people");                  // not the list of organisations meanwhile
      list.resolve({ body: [{ id: "t1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 }] });
      await waitFor(() => expect(h1()).toHaveTextContent("People"));
      expect(window.location.hash).toBe("#/people?org=t1");                        // its organisation too (R1b2)
    });

  test("an unknown view is the Overview - and the address says so, replacing the entry", async () => {
    await console_("#/nowhere");
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    expect(h1()).toHaveTextContent("Overview");
  });

  test("a view the person may not open is the Overview: a department viewer's #/manage, an operator's #/review",
    async () => {
      await console_("#/manage", { ...ANA, role: "dept_viewer", department_scope: "Finance" });
      await waitFor(() => expect(window.location.hash).toBe("#/overview"));
      expect(h1()).toHaveTextContent("Overview");
    });

  test("... and an operator's #/review", async () => {
    await console_("#/review", { ...ANA, role: "operator" });
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    expect(screen.queryByRole("heading", { name: "What the sign-in watch noticed" })).toBeNull();
  });

  test("a page opened signed out on #/trends: the sign-in comes first, then Trends", async () => {
    at("#/trends");
    fakeServer({ ...READS, "GET /api/v1/setup/status": { body: { needed: false } },
                 ...signInSteps({ ...ANA, signed_in_until: inMinutes(480) }) });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "ana@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(window.location.hash).toBe("#/trends");
  });
});

describe("what the address may not move", () => {
  test("the Account view holding new recovery codes: Back is refused - the address put back, the panel says why",
    async () => {
      const { user } = await console_("", { ...ANA, role: "operator" },
        { "POST /api/v1/auth/two-step/recovery-codes": { body: { recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } } });
      await user.click(tab("Trends"));
      await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
      await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
      await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
      await user.click(screen.getByRole("button", { name: "Make new codes" }));
      await screen.findByRole("heading", { name: "Save your new recovery codes" });
      await back();
      await waitFor(() => expect(window.location.hash).toBe("#/account"));
      expect(await screen.findByText(/^Save your new recovery codes first/)).toHaveAttribute("role", "alert");
      expect(screen.getByText("AAAA-BBBB-CCCC-DDDD")).toBeInTheDocument();
    });

  test("\"Still there?\" open: Back is put back - the page stays as it is", async () => {
    const now = Date.now();
    const soon = (ms) => new Date(now + ms).toISOString();
    const { user } = await console_("", ANA, { "GET /api/v1/auth/session": { body: { ...ANA,
      signed_in_until: soon(8 * 3600_000), idle_until: soon(60_000), now: soon(0) } } });
    await user.click(tab("Trends"));
    await screen.findByRole("alertdialog", { name: "Still there?" });
    await back();
    await waitFor(() => expect(window.location.hash).toBe("#/trends"));
    expect(h1()).toHaveTextContent("Trends");
  });

  test("the code to go on asked for: Back is put back - the page stays as it is", async () => {
    const { user } = await console_();
    await user.click(tab("Trends"));
    act(() => { window.dispatchEvent(new CustomEvent("phish-confirm-again", { detail: { id: 1, sentence: "" } })); });
    await screen.findByRole("dialog");
    await back();
    await waitFor(() => expect(window.location.hash).toBe("#/trends"));
    expect(h1()).toHaveTextContent("Trends");
  });
});

describe("signing out, and a sign-in that ended", () => {
  test("a sign-out empties the address: the next sign-in starts on the Overview", async () => {
    const { server, user } = await console_("#/trends", ANA, {
      "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
      "GET /api/v1/setup/status": { body: { needed: false } },
      [LOGIN]: { body: { next: "code", expires_at: inMinutes(5), email: "ana@example.test" } },
      "POST /api/v1/auth/login/code": { body: { ...ANA, signed_in_until: inMinutes(480) } } });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await screen.findByRole("heading", { name: "Sign in" });
    expect(window.location.hash).toBe("");
    await user.type(screen.getByLabelText("Email"), "ana@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    expect(server.sent("POST /api/v1/auth/logout")).toHaveLength(1);
  });

  test("a sign-in the server ended keeps the address: signing in again goes back there", async () => {
    at("#/trends");
    signIn(ANA);
    fakeServer({ ...READS, [`GET ${D}/trend`]: [{ status: 401, body: { detail: "Signed out after inactivity.",
      code: "idle" } }, NOT_HERE], "GET /api/v1/setup/status": { body: { needed: false } },
      ...signInSteps({ ...ANA, signed_in_until: inMinutes(480) }) });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("heading", { name: "Signed out after inactivity" });
    expect(window.location.hash).toBe("#/trends");
    await user.click(screen.getByRole("button", { name: "Sign in again" }));
    await user.type(await screen.findByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
  });

  test("an account link opened over a route is the link's page - the route never takes its token", async () => {
    await console_("#/trends", ANA, { "POST /api/v1/account/link/inspect": { body: { purpose: "invite",
      email: "new.person@example.test", organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } });
    await act(async () => { window.location.hash = "#link=violet-harbor-ceramic-47"; });
    expect(await screen.findByLabelText("New password")).toBeInTheDocument();
    expect(window.location.hash).not.toMatch(/link=|violet/);
  });

  test("never an email in the address, whatever is opened", async () => {
    const { user } = await console_();
    for (const name of ["People", "Trends", "Manage", "To review", "Overview"]) {
      await user.click(tab(name));
      expect(window.location.href).not.toMatch(/@|%40/);
    }
  });
});

// R1b2: a super administrator's organisation is in the address too - its id, as `org=` (route.js). An address that
// names another organisation of their list opens it (an Open: remembered, the last one's work moved on); one that is
// not on their list opens nothing - the one open stays, and the console's notice line says so: seen, and said once by
// its region (R1b3, the manager's finding: the picker's hidden polite line said it alone - a person who sees got
// another organisation with no reason). Nobody else's address carries an organisation.
describe("a super administrator's organisation in the address", () => {
  const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
  const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
  const OF = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE]));
  async function owner(hash = "") {
    if (hash) at(hash);
    localStorage.setItem("phish_org", "t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    const server = fakeServer({ ...READS, ...OF("t2"), "GET /api/v1/organisations": { body: LIST },
                                "GET /api/v1/tenants/t2/manage/campaigns": { body: [] } });
    render(<App />);
    await screen.findByRole("banner");
    return { server, user: userEvent.setup() };
  }
  const picked = () => screen.getByLabelText("Organisation");
  const said = () => document.querySelector(".org-pick [aria-live]").textContent;
  const REFUSED = "The organisation in the address is not on your list - showing Contoso.";
  // seen: the notice line in the page; heard: every live region holding the sentence - one, the notice line's
  const seen = (text) => screen.queryByText(text, { selector: ".main .banner" });
  const heard = (text) => [...document.querySelectorAll('[role="alert"], [role="status"], [aria-live]')]
    .filter((el) => el.textContent.includes(text));

  test("the address names the organisation open", async () => {
    const { user } = await owner();
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    await user.click(tab("People"));
    expect(window.location.hash).toBe("#/people?org=t1");
  });

  test("a page opened on another organisation of the list opens it there - and it is remembered", async () => {
    const { server } = await owner("#/trends?org=t2");
    await waitFor(() => expect(picked()).toHaveValue("t2"));
    expect(h1()).toHaveTextContent("Trends");
    expect(window.location.hash).toBe("#/trends?org=t2");
    expect(localStorage.getItem("phish_org")).toBe("t2");
    expect(server.sent("GET /api/v1/tenants/t2/dashboard/trend").length).toBeGreaterThan(0);
  });

  test("Back to another organisation's entry opens it again - on that entry's view", async () => {
    const { user } = await owner();
    await user.click(tab("People"));
    await user.selectOptions(picked(), "t2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t2"));
    tab("Trends").focus();                                 // the Open put the focus on the view's name: away from it
    await back();
    await waitFor(() => expect(picked()).toHaveValue("t1"));
    expect(h1()).toHaveTextContent("People");
    expect(h1()).toHaveFocus();
    expect(localStorage.getItem("phish_org")).toBe("t1");
  });

  test("an organisation not on the list opens nothing: the one open stays - seen and said, once", async () => {
    const { server } = await owner("#/people?org=t9");
    await waitFor(() => expect(window.location.hash).toBe("#/people?org=t1"));
    expect(picked()).toHaveValue("t1");
    expect(h1()).toHaveTextContent("People");
    expect(seen(REFUSED)).toBeInTheDocument();
    expect(heard(REFUSED)).toHaveLength(1);
    expect(heard(REFUSED)[0].closest(".shell")).toBeNull();             // the notice line's region (X5)
    expect(heard("Showing Contoso")).toEqual([]);                         // the picker's line says nothing of it
    expect(said()).toBe("");
    expect(server.requests.filter((r) => r.path.includes("/tenants/t9/"))).toEqual([]);
    expect(localStorage.getItem("phish_org")).toBe("t1");
  });

  test("none of the list open: no organisation is named as shown", async () => {
    localStorage.setItem("phish_org", "t7");                           // a remembered one that is gone
    at("#/people?org=t9");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ ...READS, "GET /api/v1/organisations": { body: LIST } });
    render(<App />);
    const alone = "The organisation in the address is not on your list.";
    await waitFor(() => expect(seen(alone)).toBeInTheDocument());
    expect(heard(alone)).toHaveLength(1);
    expect(h1()).toHaveTextContent("Organisations");
  });

  test("... and after it, an organisation opened says its own name again - the notice gone", async () => {
    const { user } = await owner("#/people?org=t9");
    await waitFor(() => expect(seen(REFUSED)).toBeInTheDocument());
    await user.selectOptions(picked(), "t2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await waitFor(() => expect(said()).toBe("Showing Fabrikam"));
    expect(seen(REFUSED)).toBeNull();
    expect(heard(REFUSED)).toEqual([]);
  });

  test("dismissed, it goes - and nothing says it again", async () => {
    const { user } = await owner("#/people?org=t9");
    await waitFor(() => expect(seen(REFUSED)).toBeInTheDocument());
    await user.click(within(seen(REFUSED)).getByRole("button", { name: "Dismiss error" }));
    expect(seen(REFUSED)).toBeNull();
    expect(heard(REFUSED)).toEqual([]);
    expect(heard("Showing Contoso")).toEqual([]);
  });

  test("an address typed in for an organisation not on the list opens nothing either - and is put back", async () => {
    const { server } = await owner();
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    await waitFor(() => expect(said()).toBe("Showing Contoso"));
    await act(async () => { window.location.hash = "#/trends?org=t9"; });
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    expect(h1()).toHaveTextContent("Overview");
    expect(seen(REFUSED)).toBeInTheDocument();
    expect(heard(REFUSED)).toHaveLength(1);
    expect(said()).toBe("");
    await act(async () => { window.location.hash = "#/people?org=t8"; });                // a second one, the same
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    expect(server.requests.filter((r) => r.path.includes("/tenants/t9/"))).toEqual([]);
  });

  test("an address changed on the sign-in screen is read at the sign-in - its organisation too", async () => {
    localStorage.setItem("phish_org", "t1");
    const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
    fakeServer({ ...READS, ...OF("t2"), "GET /api/v1/organisations": { body: LIST },
                 "GET /api/v1/setup/status": { body: { needed: false } },
                 ...signInSteps({ ...OWNER, signed_in_until: inMinutes(480) }) });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByLabelText("Email");
    await act(async () => { window.location.hash = "#/trends?org=t2"; });
    await user.type(screen.getByLabelText("Email"), "owner@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await waitFor(() => expect(picked()).toHaveValue("t2"));
    expect(h1()).toHaveTextContent("Trends");
  });

  test("a deep link's organisation waits for the sign-in too", async () => {
    at("#/trends?org=t2");
    localStorage.setItem("phish_org", "t1");
    const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
    fakeServer({ ...READS, ...OF("t2"), "GET /api/v1/organisations": { body: LIST },
                 "GET /api/v1/setup/status": { body: { needed: false } },
                 ...signInSteps({ ...OWNER, signed_in_until: inMinutes(480) }) });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "owner@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await waitFor(() => expect(picked()).toHaveValue("t2"));
    expect(h1()).toHaveTextContent("Trends");
    expect(window.location.hash).toBe("#/trends?org=t2");
  });

  test("nobody else's address carries an organisation - one in it is dropped, nothing read with it", async () => {
    const { server } = await console_("#/trends?org=t2");
    await waitFor(() => expect(window.location.hash).toBe("#/trends"));
    expect(server.requests.filter((r) => r.path.includes("/tenants/t2/"))).toEqual([]);
  });
});

// R1c (G10): the sections - and Account - are links to their addresses: a person can open one in a new tab, or copy
// it. A plain click moves here as before; a click with a key held (or another button) is the browser's - its own tab
// or window.
describe("the sections are links", () => {
  const link = (name) => within(sections()).getByRole("link", { name });
  const account = () => within(accountBlock()).getByRole("link", { name: "Account" });

  test("each names its address - the open one marked - and a plain click moves here", async () => {
    const { user } = await console_();
    expect(within(sections()).getAllByRole("link").map((a) => a.getAttribute("href")))
      .toEqual(["#/overview", "#/people", "#/trends", "#/manage", "#/review"]);
    expect(within(sections()).queryAllByRole("button")).toEqual([]);
    await waitFor(() => expect(link("Overview")).toHaveAttribute("aria-current", "page"));
    const entries = window.history.length;
    await user.click(link("People"));
    expect(window.location.hash).toBe("#/people");
    expect(window.history.length).toBe(entries + 1);
    expect(h1()).toHaveFocus();
    expect(link("People")).toHaveAttribute("aria-current", "page");
    expect(account()).toHaveAttribute("href", "#/account");
    expect(account()).not.toHaveAttribute("aria-current");
    await user.click(account());
    expect(window.location.hash).toBe("#/account");
    expect(window.history.length).toBe(entries + 2);
    expect(h1()).toHaveTextContent("Account");
    expect(h1()).toHaveFocus();
    expect(account()).toHaveAttribute("aria-current", "page");
    expect(link("People")).not.toHaveAttribute("aria-current");
  });

  test("a super administrator's name their organisation too", async () => {
    localStorage.setItem("phish_org", "t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ ...READS, "GET /api/v1/organisations": { body: [{ id: "t1", name: "Contoso", created_at: null,
                                                                   users: 1, invited: 0, employees: 3 }] } });
    render(<App />);
    await waitFor(() => expect(link("People")).toHaveAttribute("href", "#/people?org=t1"));
    expect(account()).toHaveAttribute("href", "#/account?org=t1");
  });

  test("a plain click is the console's own: the browser does not follow the link as well", async () => {
    await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    for (const [target, name] of [[() => link("Trends"), "Trends"], [account, "Account"]]) {
      const click = new MouseEvent("click", { bubbles: true, cancelable: true, button: 0 });
      act(() => { target().dispatchEvent(click); });
      expect(click.defaultPrevented, name).toBe(true);
      expect(h1()).toHaveTextContent(name);
    }
  });

  test("a click with a key held is the browser's: the console does not move, and leaves the click alone", async () => {
    await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    const helds = [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }];
    for (const target of [() => link("Trends"), account]) {
      for (const held of helds) {
        const click = new MouseEvent("click", { bubbles: true, cancelable: true, button: 0, ...held });
        act(() => { target().dispatchEvent(click); });
        expect(click.defaultPrevented, JSON.stringify(held)).toBe(false);
        expect(h1()).toHaveTextContent("Overview");
      }
    }
    // jsdom follows such a link itself (no new tab here): what it does next is heard within the test
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 0); }); });
  });

  test("they look as the buttons did: never underlined", () => {
    expect(rulesFor(".tab")).toMatch(/text-decoration:\s*none/);
    expect(rulesFor(".ghost-btn")).toMatch(/text-decoration:\s*none/);
  });
});
