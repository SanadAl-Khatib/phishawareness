// The portal's administrator screens (Phase 6a-2 + the review round): the
// sign-in binds the tab to exactly the account the server names; the
// screens after it.
import { MIN, NETWORK, authenticator, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LOGIN = "POST /api/portal/admin/auth/login";
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "super_admin", tenant_id: null };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

async function signIn(routes = {}) {
  server = portalServer({
    [ADM_SESSION]: [{ status: 401, body: { detail: "You are signed out.", code: "signed_out" } },
                    session(BOSS)],
    [LOGIN]: { body: { admin: BOSS, signed_in_until: new Date(T0 + 480 * MIN).toISOString() } },
    "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  document.getElementById("ae").value = BOSS.email;
  document.getElementById("ap").value = "correct horse battery staple";
  document.getElementById("ac").value = " 123 456 ";
  document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}

test("an overview that cannot be loaded says so in a card of its own (review C3)", async () => {
  await signIn({ "GET /api/portal/admin/overview": [
    { status: 500, body: { detail: "Internal Server Error" } }, OVERVIEW] });
  const h2 = document.querySelector("#admbody h2");
  expect(h2.textContent).toBe("The overview could not be loaded");
  expect(document.activeElement).toBe(h2);
  expect(document.body.textContent).not.toContain("Loading...");
  expect(region("oops")).toBe("Internal Server Error");
  expect(region("say")).toBe("");                       // not "Signed in." over it
  [...document.querySelectorAll("button")].find((b) => b.textContent === "Try again").click();
  await wait(200);
  expect(document.querySelector("#admbody h2").textContent).toBe("Overview");
  // the clicked button went with the card: the focus on the new heading (re-review RR-2)
  expect(document.activeElement).toBe(document.querySelector("#admbody h2"));
});

test("a session that ended while the overview loads: the signed-out screen, nothing over it", async () => {
  await signIn({ "GET /api/portal/admin/overview": { status: 401, body: {
                   detail: "You were signed out.", code: "signed_in_elsewhere" } },
                 "POST /api/portal/admin/auth/logout": { status: 204 } });
  expect(document.querySelector("h2").textContent).toBe("You are signed out");
  expect(document.getElementById("admbody")).toBeNull();
  expect(region("oops")).toBe("You were signed out.");   // that screen's reason, nothing else
});

test("the tab is bound to exactly the account the sign-in names (review CR-L6)", async () => {
  await signIn();
  expect(page.App.state.admin).toStrictEqual(BOSS);
  expect(document.getElementById("who").textContent).toBe("boss@acme.test");
});

// --- the second step (Phase 6b): PhishAwareness checks the code with the password
async function adminForm(answer) {
  server = portalServer({
    [ADM_SESSION]: { status: 401, body: { detail: "You are signed out.", code: "signed_out" } },
    [LOGIN]: answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function submit(values) {
  for (const [id, value] of Object.entries(values)) document.getElementById(id).value = value;
  document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}

test("the sign-in sends the code with the address and the password", async () => {
  await signIn();
  expect(server.sent(LOGIN).map((r) => r.json())).toEqual([
    { email: BOSS.email, password: "correct horse battery staple", code: "123 456" }]);
});

test("the code has a field of its own: named, hinted, filled in by the phone, no numbers-only keyboard", async () => {
  await adminForm({ status: 401, body: { detail: "incorrect email, password or code" } });
  const code = document.getElementById("ac");
  expect(document.querySelector('label[for="ac"]').textContent).toBe("Code from your authenticator app");
  expect(code.getAttribute("autocomplete")).toBe("one-time-code");
  expect(code.type).toBe("text");                       // a recovery code has letters
  expect(code.hasAttribute("inputmode")).toBe(false);
  expect(code.getAttribute("aria-describedby")).toBe("ac-hint ac-error");
  expect(region("ac-hint")).toContain("recovery codes");
  expect(region("ac-hint")).toContain("PhishAwareness console");
  expect(region("ac-hint")).toContain("pause the account for a while");     // review FX28
});

test("without a code nothing is sent and the field says what is missing", async () => {
  await adminForm({ status: 401, body: { detail: "incorrect email, password or code" } });
  await submit({ ae: BOSS.email, ap: "correct horse battery staple", ac: "   " });
  expect(server.sent(LOGIN)).toEqual([]);
  expect(region("ac-error")).toBe("Enter the code from your authenticator app.");
  expect(document.activeElement).toBe(document.getElementById("ac"));
});

test("a refusal is said as the server says it - a wrong code like a wrong password", async () => {
  await adminForm({ status: 401, body: { detail: "incorrect email, password or code" } });
  await submit({ ae: BOSS.email, ap: "x", ac: "000000" });
  expect(region("oops")).toBe("incorrect email, password or code");
  expect(document.getElementById("ae")).not.toBeNull();   // still the sign-in form
});

test("an account without two-step sign-in is told where to set it up", async () => {
  const where = "This account has not set up two-step sign-in yet. Sign in to the " +
    "PhishAwareness console once to set it up, then sign in here.";
  await adminForm({ status: 403, body: { detail: where } });
  await submit({ ae: BOSS.email, ap: "x", ac: "123456" });
  expect(region("oops")).toBe(where);
  expect(document.getElementById("ac")).not.toBeNull();
});

// P10 (6c review S1): changing the PhishAwareness connection needs the admin's own code
const SETTINGS = { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                           onboarding_floor: 25, inperson_after_days: 14 } };
const PUT_SETTINGS = "PUT /api/portal/admin/settings";
// the page loads the portal's copy of the trusted countries too (Phase 7b, N411 - settings-countries.test.js)
const COUNTRIES = { body: { mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                            install_off: false, lookup: { provider: "IPinfo Lite", service: false } } };

async function openSettings(routes = {}) {
  await signIn({ "GET /api/portal/admin/settings": SETTINGS, "GET /api/portal/admin/sign-in-countries": COUNTRIES,
                 ...routes });
  [...document.querySelectorAll("button")].find((b) => b.textContent === "Settings").click();
  await wait(200);
}

function saveConnection() {
  [...document.querySelectorAll("button")].find((b) => b.textContent === "Save connection").click();
}

test("the connection has a field for the admin's own code: named, hinted, filled in by the phone (P10)", async () => {
  await openSettings();
  const code = document.getElementById("sCode");
  expect(document.querySelector('label[for="sCode"]').textContent).toBe("Your code");
  expect(code.getAttribute("autocomplete")).toBe("one-time-code");
  expect(code.hasAttribute("inputmode")).toBe(false);
  expect(code.getAttribute("aria-describedby")).toBe("sCode-hint sCode-error");
  expect(document.getElementById("sCode-error").classList.contains("field-error")).toBe(true);
  expect(region("sCode-hint")).toContain("needs the code from your own authenticator app");
});

test("a code goes with one save only: the field is emptied, and focused after a refused code (P10)", async () => {
  await openSettings({ [PUT_SETTINGS]: [
    { status: 403, body: { detail: "That code is not right.", code: "wrong_code" } }, SETTINGS] });
  document.getElementById("sTid").value = "T-2";
  document.getElementById("sCode").value = " 123456 ";
  saveConnection();
  await wait(200);
  expect(server.sent(PUT_SETTINGS)[0].json()).toMatchObject({ pa_tenant_id: "T-2", code: "123456" });
  expect(document.getElementById("sCode").value).toBe("");
  expect(document.activeElement).toBe(document.getElementById("sCode"));
  // a wrong code is a problem with the field: said there, marked (re-review RR2, as FX13)
  expect(document.getElementById("sCode-error").textContent).toBe("That code is not right.");
  expect(document.getElementById("sCode").getAttribute("aria-invalid")).toBe("true");
  saveConnection();                                     // again, without a new code: none is sent
  await wait(200);
  expect(server.sent(PUT_SETTINGS)[1].json()).not.toHaveProperty("code");
});

test("a save without a change of the connection sends no code (P10)", async () => {
  await openSettings({ [PUT_SETTINGS]: SETTINGS });
  saveConnection();
  await wait(200);
  expect(server.sent(PUT_SETTINGS)[0].json()).not.toHaveProperty("code");
});

test("a change of the connection without a code: said at the code field (re-review RR2)", async () => {
  const need = "Changing the PhishAwareness connection needs your own code - type the code from your authenticator app.";
  await openSettings({ [PUT_SETTINGS]: { status: 403, body: { detail: need, code: "code_needed" } } });
  document.getElementById("sTid").value = "T-2";
  saveConnection();
  await wait(200);
  expect(document.getElementById("sCode-error").textContent).toBe(need);
  expect(document.getElementById("sCode").getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(document.getElementById("sCode"));
});

test("PhishAwareness not answering: said in the alert line, the code field not marked, the focus in it (RR2)", async () => {
  const busy = "PhishAwareness did not answer, so nothing was changed. Try again in a moment with a new code - "
    + "the one you typed may have been used.";
  await openSettings({ [PUT_SETTINGS]: { status: 503, body: { detail: busy } } });
  document.getElementById("sTid").value = "T-2";
  document.getElementById("sCode").value = "123456";
  saveConnection();
  await wait(200);
  expect(region("oops")).toBe(busy);
  expect(document.getElementById("sCode-error").textContent).toBe("");
  expect(document.getElementById("sCode").hasAttribute("aria-invalid")).toBe(false);
  expect(document.activeElement).toBe(document.getElementById("sCode"));
});

test("a refusal that is not about the code stays a notice - the code field is left alone (RR2)", async () => {
  await openSettings({ [PUT_SETTINGS]: { status: 400, body: { detail: "pa_base_url must be an http(s) URL" } } });
  document.getElementById("sUrl").value = "ftp://pa.acme.test";
  saveConnection();
  await wait(200);
  expect(document.getElementById("toast").textContent).toBe("pa_base_url must be an http(s) URL");
  expect(document.getElementById("sCode-error").textContent).toBe("");
  expect(document.getElementById("sCode").hasAttribute("aria-invalid")).toBe(false);
});

test("after a wrong code, the next save clears the field's mark - a busy answer is not about what was typed (RR2)", async () => {
  const busy = "PhishAwareness did not answer, so nothing was changed. Try again in a moment with a new code - "
    + "the one you typed may have been used.";
  await openSettings({ [PUT_SETTINGS]: [{ status: 403, body: { detail: "That code is not right.", code: "wrong_code" } },
                                       { status: 503, body: { detail: busy } }] });
  document.getElementById("sTid").value = "T-2";
  document.getElementById("sCode").value = "000000";
  saveConnection();
  await wait(200);
  expect(document.getElementById("sCode-error").textContent).toBe("That code is not right.");
  document.getElementById("sCode").value = "123456";
  saveConnection();
  await wait(200);
  expect(region("oops")).toBe(busy);
  expect(document.getElementById("sCode-error").textContent).toBe("");
  expect(document.getElementById("sCode").hasAttribute("aria-invalid")).toBe(false);
});

test("no answer at all after a code was sent: a new code is asked for (RR2)", async () => {
  await openSettings({ [PUT_SETTINGS]: NETWORK });
  document.getElementById("sTid").value = "T-2";
  document.getElementById("sCode").value = "123456";
  saveConnection();
  await wait(200);
  expect(region("oops")).toBe("The portal did not answer - try again with a new code: the one you typed may have been used.");
  expect(document.activeElement).toBe(document.getElementById("sCode"));
});

// A save paused for this network's code (Phase 7a, N125): with the admin's own
// code in it, it is not sent again - the code that answered the pause used
// that code's time step, and PhishAwareness never takes an earlier or the same
// step after it, so the save would be refused as a wrong code and counted on
// the admin's account. Said in the alert line (nothing in the field was
// wrong), the focus in the code field. Without a code it goes again as any
// paused request does. (authenticator(): a code IS its time step.)
describe("a save paused for this network's code (N125)", () => {
  const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used "
    + "before. Type the code from your authenticator app to go on.", code: "confirm_again" } };
  const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
    + "shows.";
  const WRONG = { status: 403, body: { detail: "That code is not right.", code: "wrong_code" } };
  function answerThePause(code) {
    const cc = document.getElementById("cc");
    cc.value = code;
    cc.focus();
    cc.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    return wait(400);
  }
  test("with the admin's code: not sent again, no wrong code counted - said, the focus in the code field",
    async () => {
      const app = authenticator();
      await openSettings({
        [PUT_SETTINGS]: [PAUSED, (r) => (app.take(r.json().code) ? SETTINGS : WRONG)],
        "POST /api/portal/admin/auth/session/confirm": (r) => (app.take(r.json().code) ? { body: { status: "ok" } }
                                                                                        : WRONG),
      });
      document.getElementById("sTid").value = "T-2";
      document.getElementById("sCode").value = "100";
      saveConnection();
      await wait(200);
      expect(document.getElementById("confirm-dlg").open).toBe(true);
      // the code still on screen (step 100 - authenticator()): right for the network; six digits, as the
      // question sends only a complete code (A1)
      await answerThePause("000100");
      expect(document.getElementById("confirm-dlg").open).toBe(false);
      expect(server.sent(PUT_SETTINGS)).toHaveLength(1);
      expect(app.misses).toBe(0);
      expect(region("oops")).toBe(CODE_FIRST);
      expect(document.getElementById("sCode").hasAttribute("aria-invalid")).toBe(false);
      expect(document.activeElement).toBe(document.getElementById("sCode"));
    });

  test("without a code: it goes again - once - after the code", async () => {
    await openSettings({ [PUT_SETTINGS]: [PAUSED, SETTINGS],
                         "POST /api/portal/admin/auth/session/confirm": { body: { status: "ok" } } });
    saveConnection();
    await wait(200);
    await answerThePause("000100");                  // a complete code (A1)
    expect(server.sent(PUT_SETTINGS)).toHaveLength(2);
    expect(server.sent(PUT_SETTINGS)[1].json()).not.toHaveProperty("code");
  });
});
