// What the portal's sync did to an account, and each change of Ticketing and Settings, stood on the Activity page
// under its code name ("account_closed_removed"), and the guide had a table to look it up in. Each has its words now
// (design call N3833), with what helps in its record: the address a person has now, whose account it was, which
// settings changed and from what to what. The records are the server's own (app/leavers.py, app/remediation.py,
// app/routes_admin.py): a secret is in none of them, and what is typed by people goes in as text.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { buttonsIn, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const BOSS = "boss@acme.test", ANN = "ann@acme.test", SYNC = "the portal's sync";
const row = (action, detail = null, more = {}) => ({ at: "2026-12-23T08:15:00+00:00", action, actor_email: SYNC,
                                                      subject_email: ANN, detail, ...more });
const change = (action, detail) => row(action, detail, { actor_email: BOSS, subject_email: null });
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
// the Activity page with these records: what the table shows of each - the account, what happened, by whom
async function shown(...rows) {
  server = portalServer({
    "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: BOSS, role: "org_admin", tenant_id: "t1" }),
    "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                                pending_escalations: [] } },
    "GET /api/portal/admin/activity": { body: rows }, "GET /api/portal/admin/activity/review": { body: { entries: [] } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  buttonsIn(document.getElementById("view")).find((b) => b.textContent.trim() === "Activity").click();
  await wait(200);
  return [...document.querySelectorAll("#admbody tbody tr")].map((tr) => [...tr.children].slice(1).map((td) => td.textContent));
}
const words = async (...rows) => (await shown(...rows)).map((cells) => cells[1]);

describe("what the sync did to an account", () => {
  test("closed: why, and how many sign-ins it ended", async () => {
    expect(await shown(row("account_closed_inactive", { sessions_ended: 1 }),
                       row("account_closed_removed", { sessions_ended: 0 }),
                       row("account_closed_removed", { sessions_ended: 2 }))).toEqual([
      [ANN, "Account closed: marked as departed in PhishAwareness - 1 sign-in ended", SYNC],
      [ANN, "Account closed: not on the staff list any more", SYNC],
      [ANN, "Account closed: not on the staff list any more - 2 sign-ins ended", SYNC]]);
  });

  test("another address in PhishAwareness: which, and that the account is still open", async () => {
    expect(await words(row("roster_address_changed", { address: "ann.lee@acme.test" }), row("roster_address_changed"))).toEqual([
      "Has another address in PhishAwareness, ann.lee@acme.test: the account stays open under the old one",
      "Has another address in PhishAwareness: the account stays open under the old one"]);
  });

  test("open again, or a new person's: what no longer works, whose it was, what was withdrawn", async () => {
    const done = { sessions_ended: 0, had_two_step: true, devices_forgotten: 1 };
    const given = { ...done, name_before: "Ann Lee", record_before: "r-1", record: "r-2", was_closed: true,
                    acknowledgements_withdrawn: [{ policy: "Clean desk", at: "2026-12-01T09:00:00+00:00" }] };
    expect(await words(row("account_reset_returned", done), row("account_reset_new_record", given),
                       row("account_reset_new_record", { ...given, name_before: null, acknowledgements_withdrawn: [] }),
                       row("account_reset_new_record", { ...given, acknowledgements_withdrawn: [{}, {}] }),
                       row("account_reset_new_record", { ...given, modules_withdrawn: ["Spotting phishing", "Reporting"] }),
                       row("account_reset_new_record", { ...given, acknowledgements_withdrawn: [],
                                                         modules_withdrawn: ["Reporting"] }))).toEqual([
      "Closed account opened again: the old password and authenticator app no longer work",
      "Account given to a new person, it was Ann Lee's: the old password and authenticator app no longer work, and the "
        + "onboarding starts again - 1 policy acknowledgement withdrawn",
      "Account given to a new person: the old password and authenticator app no longer work, and the onboarding starts "
        + "again",
      "Account given to a new person, it was Ann Lee's: the old password and authenticator app no longer work, and the "
        + "onboarding starts again - 2 policy acknowledgements withdrawn",
      "Account given to a new person, it was Ann Lee's: the old password and authenticator app no longer work, and the "
        + "onboarding starts again - 1 policy acknowledgement and 2 open modules withdrawn",
      "Account given to a new person, it was Ann Lee's: the old password and authenticator app no longer work, and the "
        + "onboarding starts again - 1 open module withdrawn"]);
  });

  test("linked to a new staff record: by the sync, or by the person's own link", async () => {
    const detail = { record_before: "r-1", record: "r-2" };
    expect(await shown(row("roster_record_changed", detail), row("roster_record_changed", detail, { actor_email: ANN })))
      .toEqual([[ANN, "Linked to a new staff record of the same name", SYNC],
                [ANN, "Linked to a new staff record of the same name", "the employee"]]);
  });
});

describe("a change of the portal's own settings", () => {
  test("Ticketing: which fields, the servers before and after, the header without its value - and by whom", async () => {
    expect(await shown(
      change("ticketing_changed", { changed: ["enabled"] }),
      change("ticketing_changed", { changed: ["webhook_url", "auth_header"], address: "https://new.test",
                                    address_before: "https://old.test:8443", auth_header: "dropped" }),
      change("ticketing_changed", { changed: ["webhook_url", "auth_header_name", "auth_header"], address: "https://new.test",
                                    address_before: null, auth_header: "set" }),
      change("ticketing_changed", { changed: ["webhook_url", "system_label", "auth_header"], auth_header: "removed" }))).toEqual([
      ["-", "Ticketing changed: switched on or off", BOSS],
      ["-", "Ticketing changed: the webhook address (from https://old.test:8443 to https://new.test) and the auth header "
            + "value (deleted, as the address is another server)", BOSS],
      ["-", "Ticketing changed: the webhook address (from none to https://new.test), the auth header name and the auth "
            + "header value (typed anew)", BOSS],
      ["-", "Ticketing changed: the webhook address, the system label and the auth header value (removed)", BOSS]]);
  });

  test("Settings: from what to what, the service token by its name alone", async () => {
    expect(await words(
      change("settings_changed", { changed: ["pa_base_url", "pa_tenant_id", "pa_service_token"], pa_base_url: "https://pa.test",
                                   pa_base_url_before: "http://127.0.0.1:8000", pa_tenant_id: "T-2", pa_tenant_id_before: "" }),
      change("settings_changed", { changed: ["onboarding_floor", "inperson_after_days"], onboarding_floor: 0,
                                   onboarding_floor_before: 35, inperson_after_days: 14, inperson_after_days_before: 30 }))).toEqual([
      "Settings changed: the PhishAwareness URL (from http://127.0.0.1:8000 to https://pa.test), the tenant ID (from none "
        + "to T-2) and the service token",
      "Settings changed: the onboarding baseline (from 35 to 0) and the days before in-person awareness (from 30 to 14)"]);
  });

  test("a record this page does not know, or one with no list, is still said", async () => {
    expect(await words(change("settings_changed", { changed: ["later_field"] }), change("settings_changed", {}),
                       change("ticketing_changed", null))).toEqual([
      "Settings changed: later_field", "Settings changed", "Ticketing changed"]);
  });
});

test("what people typed goes in as text", async () => {
  const evil = '<img src=x onerror="window.pwned=1">';
  const said = await words(row("roster_address_changed", { address: evil }),
                           row("account_reset_new_record", { name_before: evil }),
                           change("settings_changed", { changed: ["pa_tenant_id"], pa_tenant_id: evil, pa_tenant_id_before: "T" }));
  for (const line of said) expect(line).toContain(evil);
  expect(document.querySelector("#admbody img")).toBeNull();
});

test("every action the portal writes has its words, none its code name", async () => {
  const app = (name) => readFileSync(join(process.cwd(), "..", "portal", "app", name), "utf-8");
  const written = [...(app("leavers.py") + app("remediation.py")).matchAll(/"((?:account|roster)_[a-z_]+)"/g),
                   ...app("routes_admin.py").matchAll(/_on_record\(db, request, admin, "([a-z_]+)"/g)].map((m) => m[1]);
  const names = [...new Set(written)].sort();
  expect(names).toHaveLength(8);
  const said = await words(...names.map((name) => row(name)));
  said.forEach((line, i) => expect(line).not.toContain(names[i]));
});
