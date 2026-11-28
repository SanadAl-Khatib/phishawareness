// A1's field (the reviewer's R1-Q2; the manager's N655): the question's older pattern ".*[^ ].*" - its "." never
// matches U+2028 or U+2029 - refused six digits holding TWO of them with "Check this field." before A1's rule was
// asked, though the rule (and both servers) call such an entry complete. The pattern is widened: only an empty field,
// or one of spaces only, is "missing" (the field's own words, as before); everything else reaches A1's rule.
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const CONFIRM = "POST /api/portal/auth/session/confirm";
const ADM_CONFIRM = "POST /api/portal/admin/auth/session/confirm";
const ME = "GET /api/portal/me";
const OVERVIEW = "GET /api/portal/admin/overview";
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const OVERVIEW_BODY = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const LINE = "Type the 6 digits your authenticator app shows now.";
const MISSING = "Enter the code from your authenticator app.";
// Python's white space - what str.split() drops - by code point (N652)
const SPACE_RANGES = [[0x09, 0x0d], [0x1c, 0x1f], [0x20], [0x85], [0xa0], [0x1680], [0x2000, 0x200a], [0x2028],
                      [0x2029], [0x202f], [0x205f], [0x3000]];
const SPACES = SPACE_RANGES.flatMap(([a, b = a]) => Array.from({ length: b - a + 1 }, (_, i) => a + i));
const hex = (cp) => "U+" + cp.toString(16).toUpperCase().padStart(4, "0");
const ch = (cp) => String.fromCodePoint(cp);
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const field = () => document.getElementById("cc");
const KINDS = { employee: { enter: "employee", confirm: CONFIRM }, administrator: { enter: "admin", confirm: ADM_CONFIRM } };
async function question(kind) {
  if (kind === "employee") {
    const pages = employeePages();
    server = portalServer({ [EMP_SESSION]: session(), ...pages, [ME]: [PAUSED, pages[ME]],
                            [CONFIRM]: { body: { status: "ok" } } });
  } else {
    server = portalServer({ [ADM_SESSION]: session(ADMIN), [OVERVIEW]: [PAUSED, OVERVIEW_BODY],
                            [ADM_CONFIRM]: { body: { status: "ok" } } });
  }
  page = loadPortal();
  page.App.boot();
  page.App.enter(KINDS[kind].enter);
  await wait(200);
  expect(document.getElementById("confirm-dlg").open).toBe(true);
}
function send(typed) {
  field().value = typed;
  field().focus();
  field().form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

describe.each(Object.keys(KINDS))("the question for an %s", (kind) => {
  const { confirm } = KINDS[kind];
  test.each(SPACES.map((cp) => [hex(cp), cp]))("six digits with %s twice among them: complete - sent", async (_, cp) => {
    await question(kind);
    field().value = "12" + ch(cp) + "34" + ch(cp) + "56";
    const held = field().value;                                       // a text field drops U+000A and U+000D
    await send(held);
    expect(field().validity.patternMismatch).toBe(false);
    expect(server.sent(confirm)).toHaveLength(1);
    expect(server.sent(confirm)[0].json()).toEqual({ code: held.trim() });
  });

  test("U+2028 and U+2029 around the digits' halves (the reviewer's case): complete - sent", async () => {
    await question(kind);
    await send("123" + ch(0x2028) + "456" + ch(0x2029));
    expect(server.sent(confirm)).toHaveLength(1);
    expect(server.sent(confirm)[0].json()).toEqual({ code: "123" + ch(0x2028) + "456" });
  });

  test.each([["empty", ""], ["spaces only", "   "]])("%s: missing - the field's own words, nothing sent (as before)",
    async (_, typed) => {
      await question(kind);
      await send(typed);
      expect(server.sent(confirm)).toHaveLength(0);
      expect(document.getElementById("cc-error").textContent).toBe(MISSING);
    });

  test.each([["two line separators only", ch(0x2028) + ch(0x2028)], ["a tab only", "\t"]])(
    "%s: not missing - A1's line, nothing sent", async (_, typed) => {
      await question(kind);
      await send(typed);
      expect(server.sent(confirm)).toHaveLength(0);
      expect(document.getElementById("cc-error").textContent).toBe(LINE);
    });
});
