// Phase 8, item 9: the start card and the sign-in cards. Every screen drawn as a card on its own - the sign-in forms,
// the code step, the set-up, the recovery codes, the link page, "You are signed out", another account, a sign-in or
// training not checked - is one class of card (.auth-card; .wide for the set-up, the codes and the administrator's
// form) instead of a style written into each; the two sign-in forms open with the product's mark and name above
// their heading (App.authHead - its words escaped, whoever calls it); the start page's two choices are a card of
// two rows. Their words, headings, buttons and focus stay as they were.
import { CSS, SOURCE, loadPortal, portalServer, signedOut, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
let server = null;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
});
async function start(routes = {}) {
  server = portalServer(routes);
  const page = loadPortal();
  page.App.boot();
  await wait(200);
  return page;
}

test("no screen writes its own card style any more: one class of card, a wider one for the longer screens", () => {
  expect(SOURCE).not.toMatch(/style="max-width:\d+px;margin:6vh auto"/);
  expect((SOURCE.match(/class="card auth-card( wide)?"/g) || []).length).toBe(12);
  expect(CSS).toMatch(/\n\.auth-card\{[^}]*width:min\(430px,100%\)/);
  expect(CSS).toMatch(/\n\.auth-card\.wide\{[^}]*width:min\(560px,100%\)/);
});

test("the employee's sign-in card: the mark and the product's name above its heading, which takes the focus", async () => {
  const page = await start({ "GET /api/portal/auth/session": signedOut() });
  page.App.enter("employee");
  await wait(200);
  const card = document.querySelector("#view .auth-card");
  expect(card.querySelector(".card-brand svg").getAttribute("aria-hidden")).toBe("true");
  expect(card.querySelector(".card-brand").textContent.trim()).toBe("Awareness & Remediation Portal");
  expect(card.querySelector("h2").textContent).toBe("Sign in");
  expect(document.activeElement).toBe(card.querySelector("h2"));
});

test("the administrator's sign-in card is the wider one, with the same head", async () => {
  const page = await start();
  page.Adm.authScreen();
  const card = document.querySelector("#view .auth-card.wide");
  expect(card.querySelector(".card-brand")).not.toBeNull();
  expect(card.querySelector("h2").textContent).toBe("Administrator sign in");
});

test("the head escapes its words - whoever calls it", async () => {
  const page = await start();
  const head = page.App.authHead('<img src=x onerror="alert(1)">');
  expect(head).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
  expect(head).not.toContain("<img");
});

test("the start page: one card, its heading, and the two choices as rows of real buttons", async () => {
  await start();
  const card = document.querySelector("#view .start-card");
  expect(card.querySelector("h2").textContent).toBe("How would you like to continue?");
  expect([...card.querySelectorAll(".choose button.card")].map((b) => b.querySelector(".choose-title").textContent))
    .toEqual(["I'm an employee", "I'm an administrator"]);
  expect(document.activeElement).toBe(card.querySelector("h2"));
});
