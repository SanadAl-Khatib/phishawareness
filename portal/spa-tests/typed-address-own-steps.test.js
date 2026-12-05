// Phase 8, the manager's N1822 (D10's find D-NEW-1): the work address typed on the employee's sign-in card is carried
// from one of its screens to the next (RF24 - Sign in, Create account, Forgot password?, Back to sign in), and a link
// page's "Save my password" puts that link's address into the sign-in form it draws ("sign in with it"). But "Back to
// the start page" left the address kept: the next "I'm an employee" - the next person at a shared computer - found the
// last person's address in the field. Now an address typed is kept only inside one person's own steps: never shown again
// once the start page was gone back to (or drawn at load), after a Sign out, or after an end screen. The administrator's
// sign-in form keeps nothing typed (drawn empty each time - pinned).
import { buttonsIn, loadPortal, portalServer, signedOut, unloadPortal, wait } from "./harness.js";

const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const INSPECT = "POST /api/portal/account/link/inspect";
const COMPLETE = "POST /api/portal/account/link/complete";
const EMP_OUT = "POST /api/portal/auth/logout";
const ANN = "ann@example.test";
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  window.location.hash = "";
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent.replace(/\s+/g, " ").trim();
async function press(label) {
  const b = buttonsIn($("view")).find((x) => x.textContent.replace(/\s+/g, " ").trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// the start page's choices - each card found by its title's id
async function choose(kind) {
  $(kind === "employee" ? "choose-emp-t" : "choose-adm-t").closest("button").click();
  await wait(200);
}
// the start page; an end screen signs this browser out quietly at the server (`?ended=1`)
async function start(routes = {}) {
  server = portalServer({ [EMP_SESSION]: signedOut(), [ADM_SESSION]: signedOut(), [EMP_OUT]: { status: 204 },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  await wait(200);
}
const submit = () => $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true,
                                                                                        bubbles: true }));

describe("an address typed is kept only inside one person's own steps (N1822)", () => {
  test("a sign-in tried and refused, then Back to the start page: the next \"I'm an employee\" finds the field empty",
    async () => {
      await start({ "POST /api/portal/auth/login": { status: 401, body: { detail: "Incorrect email or password." } } });
      await choose("employee");
      expect(h1()).toBe("Sign in");
      $("le").value = ANN;
      $("lp").value = "not the password";
      submit();
      await wait(200);
      expect($("le").value).toBe(ANN);                 // its own form: as typed
      await press("Back to the start page");
      await choose("employee");
      expect(h1()).toBe("Sign in");
      expect($("le").value).toBe("");                  // was: the last person's address
    });

  test("carried to Create account, then Back to the start page: empty on every screen of the card after", async () => {
    await start();
    await choose("employee");
    $("le").value = ANN;
    await press("Create account");                     // carried there (RF24)
    expect($("re").value).toBe(ANN);
    await press("Back to the start page");
    await choose("employee");
    expect($("le").value).toBe("");
    await press("Create account");
    expect($("re").value).toBe("");
    await press("Sign in");
    await press("Forgot password?");
    expect($("fe").value).toBe("");
  });

  test("a pin - carried between the card's own screens (RF24): Sign in, Create account, Forgot password?, Back to "
    + "sign in", async () => {
    await start();
    await choose("employee");
    $("le").value = ANN;
    await press("Create account");
    expect($("re").value).toBe(ANN);
    await press("Sign in");
    expect($("le").value).toBe(ANN);
    await press("Forgot password?");
    expect($("fe").value).toBe(ANN);
    await press("Back to sign in");
    expect($("le").value).toBe(ANN);
  });

  test("a link page's \"Save my password\": the sign-in form that follows has the link's address (its own step) - and "
    + "after Back to the start page it is gone", async () => {
    await start({ [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } },
                  [COMPLETE]: { body: { email: "bob@example.test" } }, [EMP_OUT]: { body: { status: "signed_out" } } });
    window.location.hash = "#link=tok-123";
    await wait(200);
    $("np1").value = "a new long passphrase";
    $("np2").value = "a new long passphrase";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
    expect(h1()).toBe("Sign in");
    expect($("le").value).toBe("bob@example.test");
    await press("Back to the start page");
    await choose("employee");
    expect($("le").value).toBe("");
  });

  test("a pin - after an end screen: \"Sign in again\" draws the form empty (a Sign out empties it as well - forget)",
    async () => {
      await start();
      await choose("employee");
      $("le").value = ANN;
      await press("Create account");                  // carried: kept for the card's next screen
      page.App.ended("employee", { code: "idle", detail: "Ended for idling." });
      await wait(200);
      expect(h1()).toBe("You are signed out");
      await press("Sign in again");
      expect(h1()).toBe("Sign in");
      expect($("le").value).toBe("");
    });

  test("a pin - the administrator's sign-in form keeps nothing typed", async () => {
    await start();
    await choose("admin");
    $("ae").value = "boss@acme.test";
    await press("Back to the start page");
    await choose("admin");
    expect($("ae").value).toBe("");
  });
});
