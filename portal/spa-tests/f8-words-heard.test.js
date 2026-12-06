// Phase 8, chat 56 - the review's second part: A56c-4 (accessibility, LOW) with the manager's message of 02:00.
// "Press F8 to reach Dismiss." is said once per sign-in, after the words of the first note said (A56-2, N1959). A note
// that came while a modal dialog held the page was said into a region the dialog made inert - nobody heard it - and
// spent the words with it: no later note of that sign-in said them. And a note that came while the phone's drawer was
// open spent them where F8 does nothing (the drawer holds the stack with the page). Now the words go only with a note
// said while F8 can reach its Dismiss - the same test as the key's own; the next note said so carries them (N1970).
import process from "node:process";
import { buttonsIn, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const READS = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/activity": { body: [] },
  "GET /api/portal/admin/activity/review": { body: { entries: [{ id: "e1", account: "ann@example.test",
    kind: "copied_device", high: true, browser: "Firefox", network: "203.0.113.0/24", at: "2026-12-05T08:15:00+00:00",
    count: 1, reviewed_at: null, reviewed_by: null, note: null }] } },
};
const HINT = "Press F8 to reach Dismiss.";
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse("2026-12-05T09:00:00Z"));
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
async function admin({ phone = false } = {}) {
  server = portalServer(READS);
  page = loadPortal({ phone });
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// a note comes, and what the toasts' region says once it is said
async function note(words) {
  page.App.toast(words);
  await wait(150);
  return region("toast");
}

describe("the F8 words go only with a note said while F8 can reach its Dismiss (A56c-4)", () => {
  test("a note while a modal dialog holds the page (Mark reviewed): its words alone - the dialog closed, the next "
    + "note carries them", async () => {
    await admin();
    [...$("sideNav").querySelectorAll("button")].find((b) => text(b).startsWith("Activity")).click();
    await wait(200);
    buttonsIn($("view")).find((b) => text(b) === "Mark reviewed").click();
    await wait(200);
    expect($("review-dlg").open).toBe(true);
    expect(await note("Module created.")).toBe("Module created.");
    buttonsIn($("review-dlg")).find((b) => text(b) === "Cancel").click();
    await wait(200);
    expect($("review-dlg").open).toBe(false);
    expect(await note("Policy published.")).toBe(`Policy published. ${HINT}`);
    expect(await note("Module retired.")).toBe("Module retired.");             // once, as before
  });

  test("a note while the phone's drawer is open (F8 does nothing there): its words alone - the drawer closed, the "
    + "next note carries them", async () => {
    await admin({ phone: true });
    $("menuBtn").click();
    await wait(50);
    expect($("toasts").closest("[inert]")).not.toBeNull();
    expect(await note("Module created.")).toBe("Module created.");
    $("drawerClose").click();                                            // "Close menu"
    await wait(50);
    expect($("toasts").closest("[inert]")).toBeNull();
    expect(await note("Policy published.")).toBe(`Policy published. ${HINT}`);
  });

  test("in the open, the first note carries them (as before)", async () => {
    await admin();
    expect(await note("Module created.")).toBe(`Module created. ${HINT}`);
    expect(await note("Policy published.")).toBe("Policy published.");
  });
});
