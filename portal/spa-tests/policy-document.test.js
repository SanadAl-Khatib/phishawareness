// The final security review's po-app-7: an uploaded policy showed its document's NAME alone - no link, no route - and
// asked everybody to press "I have read and agree". Its card downloads the document now; one that is not on the server
// says so and offers no agreement (the server refuses it too), and the administrators' list names it.
import {
  button, buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const NAME = "Data_Handling.pdf";
const DOCUMENT = new Blob(["%PDF"]);
const policy = (more = {}) => ({ id: "p1", title: "Data handling", version: "1.0", acknowledged: false,
  acknowledged_at: null, body_html: `<p>Uploaded document: <b>${NAME}</b></p>`, file_name: NAME, file_available: true,
  ...more });
const FILE = "GET /api/portal/policies/p1/file";
const AGREE = "I have read and agree", DOWNLOAD = "Download the document";
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" };
let server, page, saved;

beforeEach(() => {
  vi.useFakeTimers();
  saved = [];
  URL.createObjectURL = vi.fn((blob) => { saved.push({ blob }); return "blob:file"; });
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() {
    Object.assign(saved.at(-1), { name: this.download, from: this.getAttribute("href") });
  });
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  delete URL.createObjectURL;
  delete URL.revokeObjectURL;
});
const $ = (id) => document.getElementById(id);
async function policies(listed, routes = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 1 }),
                          "GET /api/portal/policies": { body: listed }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("sideNav").querySelector(`[data-args='["policies"]']`).click();
  await wait(200);
}
async function press(el) {
  el.focus();
  el.click();
  await wait(200);
}

describe("an uploaded policy's document", () => {
  test("its card downloads it, under its own name; the button names the policy", async () => {
    await policies([policy()], { [FILE]: { file: DOCUMENT } });
    const b = button(DOWNLOAD);
    expect(b.getAttribute("aria-describedby")).toBe("epol-p1");
    await press(b);
    expect(saved).toEqual([{ blob: DOCUMENT, name: NAME, from: "blob:file" }]);
    expect(region("say")).toBe(`Download started - check that ${NAME} was saved.`);
    expect(server.sent(FILE)[0].headers["X-Portal-As"]).toBe("u1");           // this tab's account, as every request
    expect(document.activeElement).toBe(b);
    expect(button(AGREE)).toBeTruthy();
    await wait(60_000);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:file");
  });

  test("an agreed one can still be read again", async () => {
    await policies([policy({ acknowledged: true, acknowledged_at: "2026-12-01T09:00:00+00:00" })]);
    expect(button(DOWNLOAD)).toBeTruthy();
    expect(button(AGREE)).toBeUndefined();
  });

  test("a policy of text has no such button", async () => {
    await policies([policy({ file_name: null, file_available: null, body_html: "<p>Text.</p>" })]);
    expect(button(DOWNLOAD)).toBeUndefined();
    expect(button(AGREE)).toBeTruthy();
  });

  test("gone from the server: said, no download and nothing to agree to", async () => {
    await policies([policy({ file_available: false })]);
    expect($("view").textContent).toContain("This document cannot be opened, so it cannot be agreed to yet - tell your "
      + "administrator.");
    expect(button(DOWNLOAD)).toBeUndefined();
    expect(button(AGREE)).toBeUndefined();
  });

  test("gone after it was agreed to: said without the agreement, which stands", async () => {
    await policies([policy({ file_available: false, acknowledged: true, acknowledged_at: "2026-12-01T09:00:00+00:00" })]);
    expect($("view").textContent).toContain("This document cannot be opened - tell your administrator.");
    expect($("view").textContent).toContain("Acknowledged");
    expect(button(DOWNLOAD)).toBeUndefined();
  });

  test("a refused download: the server's sentence under the button, nothing saved", async () => {
    await policies([policy()], { [FILE]: { status: 404,
      body: { detail: "The document of this policy is not on the server." } } });
    const b = button(DOWNLOAD);
    await press(b);
    expect(b.nextElementSibling.textContent).toBe("The document of this policy is not on the server.");
    expect(saved).toEqual([]);
  });

  test("an answer that comes after the sign-out is not saved", async () => {
    const held = deferred();
    await policies([policy()], { [FILE]: () => held.promise, "POST /api/portal/auth/logout": { body: {} } });
    button(DOWNLOAD).click();
    await wait(0);
    page.App.logout();
    await wait(200);
    expect(document.querySelector("h1").textContent).toBe("How would you like to continue?");
    held.resolve({ file: DOCUMENT });
    await wait(200);
    expect(saved).toEqual([]);
  });

  test("a sign-in that has ended: that screen, nothing saved", async () => {
    await policies([policy()], { [FILE]: signedOut("idle", "You were signed out after 30 minutes without activity."),
                                 "POST /api/portal/auth/logout": { status: 204 } });
    await press(button(DOWNLOAD));
    expect(document.querySelector("h1").textContent).toBe("You are signed out");
    expect(saved).toEqual([]);
  });

  test("paused for the code of a new network: it comes once the code is right", async () => {
    await policies([policy()], {
      [FILE]: [{ status: 401, body: { code: "confirm_again", detail: "A network this sign-in has not used." } },
               { file: DOCUMENT }],
      "POST /api/portal/auth/session/confirm": { body: { status: "ok" } } });
    await press(button(DOWNLOAD));
    // shown again meanwhile: the page asks one paused read again to see whether another tab answered - never this one,
    // whose answer is no JSON
    document.dispatchEvent(new Event("visibilitychange"));
    await wait(200);
    expect(server.sent(FILE)).toHaveLength(1);
    $("cc").value = "123456";
    $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(saved).toEqual([{ blob: DOCUMENT, name: NAME, from: "blob:file" }]);
  });

  test("... and when that code was typed for another request while this one was on its way", async () => {
    const AGAIN = { status: 401, body: { code: "confirm_again", detail: "A network this sign-in has not used." } };
    const held = deferred();
    await policies([policy()], { [FILE]: [() => held.promise, { file: DOCUMENT }],
      "GET /api/portal/history": [AGAIN, { body: [] }],
      "POST /api/portal/auth/session/confirm": { body: { status: "ok" } } });
    await press(button(DOWNLOAD));
    $("sideNav").querySelector(`[data-args='["history"]']`).click();
    await wait(200);
    $("cc").value = "123456";
    $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(saved).toEqual([]);
    held.resolve(AGAIN);
    await wait(200);
    expect($("confirm-dlg").open).toBe(false);                    // the code covers it: nothing more is asked
    expect(saved).toEqual([{ blob: DOCUMENT, name: NAME, from: "blob:file" }]);
  });
});

test("the administrators' list: which uploaded policy has lost its document", async () => {
  const row = (id, title, more) => ({ id, title, version: "1.0", acks: 0, of_users: 2, triggers_remediation: false,
                                      active: true, file_name: NAME, file_available: true, ...more });
  server = portalServer({ "GET /api/portal/admin/auth/session": session(BOSS),
    "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 2, modules: 2, flagged: [], recent_tickets: [],
                                                pending_escalations: [] } },
    "GET /api/portal/admin/modules": { body: [] },
    "GET /api/portal/admin/policies": { body: [row("p1", "There"), row("p2", "Gone", { file_available: false }),
      row("p3", "Text", { file_name: null, file_available: null })] } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  buttonsIn($("view")).find((b) => b.textContent.trim() === "Policies").click();
  await wait(200);
  const pills = [...document.querySelectorAll("#view tbody th")].map((th) => th.querySelector(".pill")?.textContent);
  expect(pills).toEqual(["file", "file missing", undefined]);
});
