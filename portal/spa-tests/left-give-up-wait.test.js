// The reviewer's R3-Q1 (R2-F1's N931): a password step pressed while this tab's give-up of a left sign-in is on its
// way waited for that answer with no bound - a cancel the browser holds open held the sign-in: "Signing in..." stayed
// and its button stayed held. Now it waits 5 seconds at most, then the step goes: once, with the password typed at the
// press (for that step the race R2-F1 closed is open again - a give-up answered after its yes removes its cookies).
// An answer in time: the step goes at that answer, as before.
import { deferred, employeePages, loadPortal, portalServer, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const CANCEL = "POST /api/portal/auth/login/cancel";
const EMAIL = "ann@example.test";
const STEP = { next: "code", email: EMAIL, expires_at: "2026-11-28T09:05:00+00:00" };
const START = "How would you like to continue?";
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

const $ = (id) => document.getElementById(id);
const h2 = () => $("view").querySelector("h2").textContent;
const button = (label) => [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === label);
const yes = (proof) => { document.cookie = `portal_pending_csrf=${proof}; path=/`; return { body: STEP }; };
function submit(values) {
  for (const [id, v] of Object.entries(values)) $(id).value = v;
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
}
const password = () => submit({ le: EMAIL, lp: "correct horse battery staple" });
// "I'm an employee", the password sent (#1, held), "Back to the start page", "I'm an employee" again, then #1's late
// yes: given up at once (nothing newer on its way) - and that cancel's answer held by `cancel`
async function giveUpOnItsWay(second, cancel) {
  const first = deferred();
  server = portalServer({ [EMP_SESSION]: signedOut(), ...employeePages(),
                          [LOGIN]: [() => first.promise, () => second.promise], [CANCEL]: () => cancel.promise });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  password();
  await wait(200);
  button("Back to the start page").click();
  await wait(200);
  page.App.enter("employee");
  await wait(200);
  first.resolve(yes("proof-1"));
  await wait(200);
  expect(server.sent(CANCEL)).toHaveLength(1);
  expect(h2()).toBe("Sign in");
}

test("no answer to the give-up in 5 seconds: the step is sent then - once, with the password typed at the press",
  async () => {
    const second = deferred(), cancel = deferred();
    await giveUpOnItsWay(second, cancel);
    password();
    await wait(100);
    $("lp").value = "";                                               // the field changed meanwhile
    await wait(4_790);
    expect(server.sent(LOGIN)).toHaveLength(1);                       // still waiting at 4.9 s
    await wait(110);
    expect(server.sent(LOGIN)).toHaveLength(2);                       // sent at 5 s
    expect(server.sent(LOGIN)[1].json()).toEqual({ email: EMAIL, password: "correct horse battery staple" });
    second.resolve(yes("proof-2"));
    await wait(400);
    expect(h2()).toBe("Enter your code");
    await wait(10_000);
    expect(server.sent(LOGIN)).toHaveLength(2);                       // once
  });

test("an answer in time: the step goes at that answer - and not again at 5 seconds (as before)", async () => {
  const second = deferred(), cancel = deferred();
  await giveUpOnItsWay(second, cancel);
  password();
  await wait(2_000);
  expect(server.sent(LOGIN)).toHaveLength(1);
  cancel.resolve({ body: { status: "cancelled" } });
  await wait(100);
  expect(server.sent(LOGIN)).toHaveLength(2);
  await wait(10_000);
  expect(server.sent(LOGIN)).toHaveLength(2);
});

test("the form left during those 5 seconds: the step is not sent (as before)", async () => {
  const second = deferred(), cancel = deferred();
  await giveUpOnItsWay(second, cancel);
  password();
  await wait(1_000);
  button("Back to the start page").click();
  await wait(10_000);
  expect(server.sent(LOGIN)).toHaveLength(1);
  expect(h2()).toBe(START);
});
