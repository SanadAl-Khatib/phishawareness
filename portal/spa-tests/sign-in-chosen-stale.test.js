// Phase 8, the fix round of the re-review: the code review's C-2 - item 16 (b) answers only the latest choice's check
// ("I'm an employee" / "I'm an administrator"); the start page and a link page make an earlier one stale, but "Sign in"
// on the card "Your sign-in could not be checked" did not. On that card "Try again" sends a check (only that button is
// busy) and "Sign in" draws the sign-in form at once: the check's late answer was still the latest - a 503 drew the
// card again over the form being typed in (the alert said, the focus moved), a "signed out" drew the form again (what
// was typed lost). Now "Sign in" is a choice too: the check it leaves draws, says and takes nothing.
import { deferred, loadPortal, portalServer, region, session, unloadPortal, wait, buttonsIn } from "./harness.js";

const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const SIGNED_OUT = { status: 401, body: { detail: "You are signed out.", code: "signed_out" } };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
async function press(label) {
  const b = buttonsIn($("view")).find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// the start page's choice, its check answered 503 (the card), then "Try again" - that check held - then "Sign in"
async function signInChosen(kind, path) {
  const held = deferred();
  server = portalServer({ [path]: [BUSY, () => held.promise] });
  const page = loadPortal();
  page.App.boot();
  page.App.enter(kind);
  await wait(200);
  expect(h1()).toBe("Your sign-in could not be checked");
  await press("Try again");
  await press("Sign in");
  return held;
}

describe("\"Sign in\" on the card leaves the check \"Try again\" sent (C-2)", () => {
  test.each([
    ["an employee", "employee", EMP_SESSION, "Sign in", "le"],
    ["an administrator", "admin", ADM_SESSION, "Administrator sign in", "ae"],
  ])("%s: its late 503 draws nothing over the sign-in form, says nothing, moves no focus", async (_, kind, path,
    title, field) => {
    const held = await signInChosen(kind, path);
    expect(h1()).toBe(title);
    $(field).value = "ann@example.test";
    $(field).focus();
    held.resolve(BUSY);
    await wait(200);
    expect(h1()).toBe(title);                                         // was: the card again
    expect($(field).value).toBe("ann@example.test");
    expect(document.activeElement).toBe($(field));
    expect(region("oops")).toBe("");
  });

  test("an employee: its late \"signed out\" draws the form no second time - what was typed stays", async () => {
    const held = await signInChosen("employee", EMP_SESSION);
    $("le").value = "ann@example.test";
    $("lp").value = "secret";
    $("lp").focus();
    held.resolve(SIGNED_OUT);
    await wait(200);
    expect([$("le").value, $("lp").value]).toEqual(["ann@example.test", "secret"]);   // was: the form drawn again
    expect(document.activeElement).toBe($("lp"));
  });

  test("a pin: \"Try again\" alone is answered as before - signed in, the pages", async () => {
    server = portalServer({ [EMP_SESSION]: [BUSY, session()], "GET /api/portal/me": { body: { id: "u1",
      email: "ann@example.test", status: "active", outstanding_count: 0, unacked_policies: 0, needs_inperson: false,
      risk: { band: "Low", hrs: 10 } } }, "GET /api/portal/assignments": { body: [] },
                            "GET /api/portal/policies": { body: [] } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await press("Try again");
    expect(h1()).toBe("My training");
  });
});
