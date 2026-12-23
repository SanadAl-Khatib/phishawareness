// Phase 9c, F-c (TS-5, the eleventh adversarial check's; older than Phase 9c): the administrator signs in on this
// page's own address, so a browser may keep that password - and it filled it into the ticket webhook's two fields: the
// e-mail address into "Auth header name", the password into "Auth header value" (seen in Chrome 159 with no header name
// saved; the settings' tenant ID and service token the same, with no tenant ID saved). A Save made for another setting
// then stored both, and a ticket sends what is stored out. The two fields that hold a stored secret say they are no
// sign-in's password, and carry what the Claude key's field in the console carries for the password managers that read
// their own attribute alone; the field right before each says it is no user name.
// Since chat 75 (N3836) the two are text fields drawn as dots, as the console's four (the final security review's
// screens-5): Chromium takes a "new-password" field that goes empty after a save for a changed password, and offered to
// keep the secret, in clear, in the browser's password store.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { CSS, SCRIPTS, buttonsIn, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const CONFIG = "PUT /api/portal/admin/ticket-config";
const SETTINGS_PUT = "PUT /api/portal/admin/settings";
const SAVED = { email: "boss@acme.test", password: "the-administrators-own-password" };
const TICKETING = { enabled: false, webhook_url: "https://hook.acme.test/x", auth_header_name: null,
                    auth_header_set: false, system_label: "Jira" };
const SETTINGS = { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                   onboarding_floor: 25, inperson_after_days: 14 };
const COUNTRIES = { mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                    install_off: false, lookup: { provider: "IPinfo Lite", service: false } };
let server = null;
beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
async function press(words) {
  buttonsIn($("view")).find((b) => b.textContent.trim() === words).click();
  await wait(200);
}
async function open(name) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: SAVED.email,
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } },
                          "GET /api/portal/admin/ticket-config": { body: TICKETING },
                          "GET /api/portal/admin/tickets": { body: [] }, [CONFIG]: { body: {} },
                          "GET /api/portal/admin/settings": { body: SETTINGS }, [SETTINGS_PUT]: { body: {} },
                          "GET /api/portal/admin/sign-in-countries": { body: COUNTRIES } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await press(name);
}
// What a browser does with the password it keeps for this address, once such a page is drawn (jsdom has no password
// manager; this is Chrome 159's, as it was seen): an empty password field gets it - unless its autocomplete says
// "new-password" - and an empty text field right before it gets the user name, whatever that field's own says.
function browserFills() {
  const fields = [...document.querySelectorAll("#view input")].filter((f) => ["text", "email", "password"].includes(f.type));
  fields.forEach((field, at) => {
    if (field.type !== "password" || field.value || field.autocomplete === "new-password") return;
    field.value = SAVED.password;
    if (at && fields[at - 1].type !== "password" && !fields[at - 1].value) fields[at - 1].value = SAVED.email;
  });
}

test("the ticket webhook saved for another setting: nothing of the administrator's own sign-in goes with it", async () => {
  await open("Ticketing");
  browserFills();
  $("tUrl").value = "https://hook.acme.test/new";
  await press("Save");
  expect(server.sent(CONFIG).map((r) => r.json())).toEqual([
    { enabled: false, webhook_url: "https://hook.acme.test/new", auth_header_name: "", system_label: "Jira" }]);
});

test("the settings saved for another one: no service token goes with it", async () => {
  await open("Settings");
  browserFills();
  $("sFloor").value = "30";
  await press("Save connection");
  expect(server.sent(SETTINGS_PUT).map((r) => r.json())).toEqual([
    { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", onboarding_floor: 30, inperson_after_days: 14 }]);
});

test("a header's value and a token typed there are still what is saved", async () => {
  await open("Ticketing");
  $("tHName").value = "Authorization";
  $("tHVal").value = "Bearer 47";
  await press("Save");
  expect(server.sent(CONFIG)[0].json()).toMatchObject({ auth_header_name: "Authorization",
                                                        auth_header_value: "Bearer 47" });
});

// the attributes the password managers read: the Claude key's field has the same (AIProvider.jsx, SR-11)
const LEFT_ALONE = { "data-1p-ignore": "", "data-lpignore": "true", "data-bwignore": "" };
const said = (field, names) => Object.fromEntries(names.map((name) => [name, field.getAttribute(name)]));
test.each([["Ticketing", "tHVal"], ["Settings", "sToken"]])(
  "%s: %s is a stored secret - no sign-in's password to a browser, left alone by the password managers", async (page, id) => {
    await open(page);
    const it = { type: "text", autocomplete: "off", spellcheck: "false", autocapitalize: "off", writingsuggestions: "false",
                 "data-secret": "", ...LEFT_ALONE };
    expect(said($(id), Object.keys(it))).toEqual(it);
  });

test.each([["Ticketing", "tHName"], ["Settings", "sTid"]])("%s: %s, right before a stored secret, is no user name",
  async (page, id) => {
    await open(page);
    const it = { autocomplete: "off", spellcheck: "false", autocapitalize: "off", ...LEFT_ALONE };
    expect(said($(id), Object.keys(it))).toEqual(it);
  });

test("they are drawn as dots, their hints in words", () => {
  expect(CSS).toMatch(/^input\[data-secret\]\{-webkit-text-security:disc\}$/m);
  expect(CSS).toMatch(/^input\[data-secret\]::placeholder\{-webkit-text-security:none\}$/m);
});

// the rule for every field to come: a password field of the page says which password it takes
test("each password field the page can draw says whether it takes the sign-in's password or another", () => {
  const files = [...SCRIPTS, "index.html"].map((name) => readFileSync(join(process.cwd(), "..", "portal", "app",
                                                                           "static", name), "utf-8"));
  const tags = files.flatMap((text) => text.match(/<input\b[^>]*type="password"[^>]*/g) || []);
  const kinds = tags.map((tag) => [tag.match(/id="([^"]+)"/)[1], (tag.match(/autocomplete="([^"]+)"/) || [])[1]]);
  expect(Object.fromEntries(kinds)).toEqual({ ap: "current-password", lp: "current-password", np1: "new-password",
                                              np2: "new-password" });
});
