// The code to go on (Phase 7b, A1 - the manager's N643, N644, N652): the question "Type your code to go on"
// sends what was typed only when it is a COMPLETE code - what the server's own check (both apps'
// totp.normalise) reads as the authenticator's code: at most 64 characters that, with every white-space
// character dropped (exactly Python's 29 - what str.split() drops), are 6 decimal digits of any script.
// Anything else that is not empty: nothing is sent, no try is counted, the entry stays, the focus in (or back
// in) the field, the field marked as a refused code is, its error line "Type the 6 digits your authenticator
// app shows now." - until the next send. The rule reads what the page sends (the trimmed value, as before).
// The empty field: as before. For employees AND the portal's administrators. The sign-in's own code steps
// are not this question: they stay as they were.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const CONFIRM = "POST /api/portal/auth/session/confirm";
const ADM_CONFIRM = "POST /api/portal/admin/auth/session/confirm";
const ME = "GET /api/portal/me";
const OVERVIEW = "GET /api/portal/admin/overview";
const LOGIN = "POST /api/portal/auth/login";
const CODE = "POST /api/portal/auth/login/code";
const ADM_LOGIN = "POST /api/portal/admin/auth/login";
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const OVERVIEW_BODY = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const LINE = "Type the 6 digits your authenticator app shows now.";
const MISSING = "Enter the code from your authenticator app.";         // the empty field's words (as before)
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
// Python's white space - what str.split() drops - by code point (N652): 29 characters
const SPACE_RANGES = [[0x09, 0x0d], [0x1c, 0x1f], [0x20], [0x85], [0xa0], [0x1680], [0x2000, 0x200a], [0x2028],
                      [0x2029], [0x202f], [0x205f], [0x3000]];
const SPACES = SPACE_RANGES.flatMap(([a, b = a]) => Array.from({ length: b - a + 1 }, (_, i) => a + i));
// white space to JavaScript (U+FEFF), to Unicode once (U+180E), or a zero-width one (U+200B) - not to Python
const NOT_SPACES = [0xfeff, 0x200b, 0x180e];
const hex = (cp) => "U+" + cp.toString(16).toUpperCase().padStart(4, "0");
const ch = (cp) => String.fromCodePoint(cp);
const digits = (...cps) => String.fromCodePoint(...cps);
const ARABIC_INDIC = digits(0x661, 0x662, 0x663, 0x664, 0x665, 0x666);           // six Arabic-Indic digits
// The class as the source must write it (N652): escapes only - a backslash, "u", four hex digits each.
const esc = (cp) => "\\u" + cp.toString(16).padStart(4, "0");
const CLASS = "[" + SPACE_RANGES.map(([a, b]) => (b === undefined ? esc(a) : esc(a) + "-" + esc(b))).join("") + "]";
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

const asked = () => document.getElementById("confirm-dlg");
const field = () => document.getElementById("cc");
const KINDS = {
  employee: { enter: "employee", confirm: CONFIRM, again: ME },
  administrator: { enter: "admin", confirm: ADM_CONFIRM, again: OVERVIEW },
};
// A page whose first read is paused for this network's code: the question is up, its field focused.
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
  expect(asked().open).toBe(true);
  expect(document.activeElement).toBe(field());
}
// Enter in the field (the focus stays there), or "Go on" pressed (the focus on that button).
function send(typed, { by = "enter" } = {}) {
  field().value = typed;
  const form = field().form;
  if (by === "enter") {
    field().focus();
    form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  } else {
    const go = [...form.querySelectorAll("button")].find((b) => b.textContent.trim() === "Go on");
    go.focus();
    go.click();
  }
  return wait(200);
}
// Not a complete code: nothing sent (no try counted), the question stays, the entry stays, the field marked as
// a refused code is (its error line, aria-invalid, the dialog's alert heard), nothing checked, the focus in it.
function notSent(kind, typed) {
  expect(server.sent(KINDS[kind].confirm)).toHaveLength(0);
  expect(asked().open).toBe(true);
  expect(field().value).toBe(typed);
  expect(document.getElementById("cc-error").textContent).toBe(LINE);
  expect(field().getAttribute("aria-invalid")).toBe("true");
  const alert = document.getElementById("confirm-err");
  expect(alert.textContent).toBe(LINE);
  expect(alert.classList.contains("sr-only")).toBe(true);           // heard - the line is seen (as a wrong code)
  expect(document.getElementById("confirm-status").textContent).toBe("");
  expect(document.activeElement).toBe(field());
  expect(server.sent(KINDS[kind].again)).toHaveLength(1);           // the paused read still waits
}

describe.each(Object.keys(KINDS))("the question for an %s", (kind) => {
  const { confirm, again } = KINDS[kind];

  test.each(SPACES.map((cp) => [hex(cp), cp]))(
    "six digits with %s between them: a complete code - sent as the page sends it (the trimmed value)",
    async (_, cp) => {
      await question(kind);
      const typed = "123" + ch(cp) + "456";
      field().value = typed;
      // a text field drops line breaks from what it holds (U+000A, U+000D) - as every browser's does
      const held = field().value;
      expect(held).toBe(cp === 0x0a || cp === 0x0d ? "123456" : typed);
      await send(held);
      expect(server.sent(confirm)).toHaveLength(1);
      expect(server.sent(confirm)[0].json()).toEqual({ code: held.trim() });
      expect(asked().open).toBe(false);
      expect(server.sent(again)).toHaveLength(2);                   // the paused read went again
    });

  test.each(NOT_SPACES.map((cp) => [hex(cp), cp]))(
    "six digits with %s between them: not a complete code - nothing sent, the line said at the field",
    async (_, cp) => {
      await question(kind);
      const typed = "123" + ch(cp) + "456";
      await send(typed);
      notSent(kind, typed);
    });

  test("six Arabic-Indic digits: sent as typed", async () => {
    await question(kind);
    await send(ARABIC_INDIC);
    expect(server.sent(confirm)).toHaveLength(1);
    expect(server.sent(confirm)[0].json()).toEqual({ code: ARABIC_INDIC });
    expect(asked().open).toBe(false);
  });

  test("U+FEFF before and after the digits: the page sends the trimmed value, a complete code", async () => {
    await question(kind);
    await send(ch(0xfeff) + "123456" + ch(0xfeff));
    expect(server.sent(confirm)).toHaveLength(1);
    expect(server.sent(confirm)[0].json()).toEqual({ code: "123456" });
  });

  test.each([
    ["five digits", "12345"],
    ["seven digits", "1234567"],
    ["six digits and a letter", "123456a"],
    ["letters", "abcdef"],
    ["a recovery code (this question takes only the app's code)", "7KQ2-M9XD"],
    ["six digits written with a superscript (no decimal digit)", "12345" + ch(0xb2)],
    ["a tab only (not empty: the field holds something)", "\t"],
    ["65 characters, the spaces inside", "1" + " ".repeat(59) + "23456"],
  ])("%s: nothing sent, the line said at the field", async (_, typed) => {
    await question(kind);
    await send(typed);
    notSent(kind, typed);
  });

  test("64 characters, the spaces inside: a complete code - sent", async () => {
    await question(kind);
    const typed = "1" + " ".repeat(58) + "23456";
    expect(typed).toHaveLength(64);
    await send(typed);
    expect(server.sent(confirm)).toHaveLength(1);
    expect(server.sent(confirm)[0].json()).toEqual({ code: typed });
  });

  test("\"Go on\" pressed: nothing sent, the focus comes back to the field", async () => {
    await question(kind);
    await send("12345", { by: "button" });
    notSent(kind, "12345");
  });

  test("the empty field: as before - the field's own words, nothing sent", async () => {
    await question(kind);
    await send("");
    expect(server.sent(confirm)).toHaveLength(0);
    expect(document.getElementById("cc-error").textContent).toBe(MISSING);
    expect(field().getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(field());
  });

  test("spaces only: as before - the field's own words, nothing sent", async () => {
    await question(kind);
    await send("   ");
    expect(server.sent(confirm)).toHaveLength(0);
    expect(document.getElementById("cc-error").textContent).toBe(MISSING);
  });

  test("the mark and the line go at the next send - a complete code then goes", async () => {
    await question(kind);
    await send("12345");
    notSent(kind, "12345");
    await send("1234");                                             // still not one: said again
    notSent(kind, "1234");
    field().value = "123456";
    field().focus();
    field().form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    // as it is sent: the line and the mark are gone
    expect(document.getElementById("cc-error").textContent).toBe("");
    expect(field().hasAttribute("aria-invalid")).toBe(false);
    await wait(200);
    expect(server.sent(confirm)).toHaveLength(1);
    expect(server.sent(confirm)[0].json()).toEqual({ code: "123456" });
    expect(asked().open).toBe(false);
    expect(server.sent(again)).toHaveLength(2);
  });

  test("a complete code that is wrong: as before - said, emptied, the focus in the field", async () => {
    await question(kind);
    server.on(confirm, { status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await send("111111");
    expect(server.sent(confirm)).toHaveLength(1);
    expect(document.getElementById("cc-error").textContent).toBe(WRONG);
    expect(field().value).toBe("");
    expect(document.activeElement).toBe(field());
  });
});

describe("only this question changes (N644)", () => {
  test("the employee's sign-in code step sends what was typed, as before", async () => {
    server = portalServer({
      [EMP_SESSION]: signedOut(),
      [LOGIN]: () => {
        document.cookie = "portal_pending_csrf=proof-1; path=/";
        return { body: { next: "code", email: "ann@example.test",
                         expires_at: new Date(T0 + 5 * 60_000).toISOString().replace("Z", "+00:00") } };
      },
      [CODE]: { status: 403, body: { detail: WRONG, code: "wrong_code" } },
    });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    document.getElementById("le").value = "ann@example.test";
    document.getElementById("lp").value = "correct horse battery staple";
    document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    document.getElementById("cs").value = "12345";
    document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(server.sent(CODE)).toHaveLength(1);
    expect(server.sent(CODE)[0].json()).toEqual({ code: "12345" });
  });

  test("the administrator's sign-in sends what was typed, as before", async () => {
    server = portalServer({ [ADM_SESSION]: signedOut(),
                            [ADM_LOGIN]: { status: 401, body: { detail: "Incorrect email, password or code." } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    document.getElementById("ae").value = ADMIN.email;
    document.getElementById("ap").value = "correct horse battery staple";
    document.getElementById("ac").value = "12345";
    document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(server.sent(ADM_LOGIN)).toHaveLength(1);
    expect(server.sent(ADM_LOGIN)[0].json().code).toBe("12345");
  });
});

describe("the rule's white space, in the source (N652)", () => {
  const SOURCE = readFileSync(join(process.cwd(), "..", "portal", "app", "static", "app.js"), "utf-8");
  const lines = SOURCE.split("\n").filter((l) => l.includes("const completeCode="));

  test("one line holds the rule, and it is plain ASCII - no invisible character written as itself", () => {
    expect(lines).toHaveLength(1);
    const odd = [...lines[0]].filter((c) => c.codePointAt(0) > 0x7e || (c.codePointAt(0) < 0x20 && c !== "\r"));
    expect(odd.map((c) => hex(c.codePointAt(0)))).toEqual([]);
  });

  test("its class is Python's 29 white-space characters, written in escapes", () => {
    expect(lines).toHaveLength(1);
    expect(lines[0].split(CLASS)).toHaveLength(2);                 // once
    expect(lines[0]).toContain("/^\\p{Nd}{6}$/u");
  });
});
