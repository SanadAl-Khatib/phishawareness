// One watch, one poll chain (review C8 = CR-L1 = SEC-L6a): "Stay signed in"
// while a poll is on its way must not let that poll's OLDER answer reopen the
// dialog, start a second chain of polls, send two keepalives, or speak over a
// screen that replaced the dialog meanwhile.
import {
  MIN, NETWORK, button, deferred, dialog, employeePages, loadPortal, portalServer, pressEscape, region,
  session, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const KEEP = "POST /api/portal/auth/session/keepalive";
const OUT = "POST /api/portal/auth/logout";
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

async function signedIn(routes) {
  server = portalServer({ ...employeePages(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(0);
}

// GET .../session: the first `n` answers say the idle end is 3 minutes after
// T0; answer n+1 is held until the test lets it go (with that same, by then
// old, answer); later ones say what `later` says.
function sessionsWithAHeldOne(n, later) {
  const old = session({ idleMin: 3 });
  const held = deferred();
  let count = 0;
  return {
    held,
    answer: async () => {
      count += 1;
      if (count <= n) return old();
      if (count === n + 1) { await held.promise; return old(); }
      return later();
    },
  };
}

test("an older answer, arriving after Stay signed in, does not reopen the dialog", async () => {
  const s = sessionsWithAHeldOne(3, session({ idleMin: 30 }));
  await signedIn({ [SESSION]: s.answer, [KEEP]: session({ idleMin: 30 }) });
  await wait(MIN + 1000);                       // poll 3 opened the dialog (1: the load, 2: at once)
  expect(dialog().open).toBe(true);
  await wait(30_000);                           // poll 4 is on its way (held)
  button("Stay signed in", dialog()).click();
  await wait(200);
  expect(dialog().open).toBe(false);
  s.held.resolve();                             // poll 4's answer: from before the keepalive
  await wait(200);
  expect(dialog().open).toBe(false);
  expect(region("say")).toBe("You are still signed in.");
});

test("after that, one chain of polls - not two", async () => {
  const s = sessionsWithAHeldOne(3, session({ idleMin: 30 }));
  await signedIn({ [SESSION]: s.answer, [KEEP]: session({ idleMin: 30 }) });
  await wait(MIN + 1000);
  await wait(30_000);
  button("Stay signed in", dialog()).click();
  await wait(200);
  s.held.resolve();
  await wait(200);
  const before = server.sent(SESSION).length;
  await wait(10 * MIN);
  expect(server.sent(SESSION).length - before).toBeLessThanOrEqual(10);   // once a minute
});

test("a plain Stay (the next poll only planned) leaves one chain too", async () => {
  await signedIn({ [SESSION]: session({ idleMin: 3 }), [KEEP]: session({ idleMin: 30 }) });
  await wait(MIN + 1000);                       // the dialog; the next poll planned in 30 s
  server.on(SESSION, session({ idleMin: 30 }));
  button("Stay signed in", dialog()).click();
  await wait(200);
  const before = server.sent(SESSION).length;
  await wait(10 * MIN);
  expect(server.sent(SESSION).length - before).toBeLessThanOrEqual(10);
});

test("an older poll that got no answer does not move the next question earlier", async () => {
  const s = sessionsWithAHeldOne(3, session({ idleMin: 30 }));
  const answer = s.answer;
  let failNext = false;
  await signedIn({ [SESSION]: async (r) => { const a = await answer(r); return failNext ? NETWORK : a; },
                   [KEEP]: session({ idleMin: 30 }) });
  await wait(MIN + 1000);
  await wait(30_000);                           // poll 4 held
  button("Stay signed in", dialog()).click();
  await wait(200);
  failNext = true;
  s.held.resolve();                             // ... and then it fails
  await wait(200);
  failNext = false;
  const before = server.sent(SESSION).length;
  await wait(59_000);                           // Stay's answer said: next question in a minute
  expect(server.sent(SESSION)).toHaveLength(before);
});

test("after a Stay, the next Still there? can be answered too", async () => {
  await signedIn({ [SESSION]: session({ idleMin: 3 }), [KEEP]: session({ idleMin: 3 }) });
  await wait(MIN + 1000);
  button("Stay signed in", dialog()).click();
  await wait(200);
  expect(dialog().open).toBe(true);             // that answer: still within the two minutes
  button("Stay signed in", dialog()).click();
  await wait(200);
  expect(server.sent(KEEP)).toHaveLength(2);
});

test("a Stay that fails after the user signed out says nothing over the new screen", async () => {
  const held = deferred();
  await signedIn({ [SESSION]: session({ idleMin: 3 }), [OUT]: { body: { status: "signed_out" } },
                   [KEEP]: async () => { await held.promise; return { status: 503, body: { detail: "busy" } }; } });
  await wait(MIN + 1000);
  button("Stay signed in", dialog()).click();
  await wait(0);
  button("Sign out", dialog()).click();
  await wait(200);
  held.resolve();
  await wait(200);
  expect(region("oops")).toBe("");
  expect(dialog().open).toBe(false);
});

test("a Stay that fails after another tab's activity closed the dialog does not reopen it", async () => {
  // re-review RR-1: the poll said "used in another tab" (the idle end 30 min
  // away); the failed keepalive brought back a modal that no longer applied
  const held = deferred();
  await signedIn({ [SESSION]: session({ idleMin: 3 }),
                   [KEEP]: async () => { await held.promise; return { status: 503, body: { detail: "busy" } }; } });
  await wait(MIN + 1000);
  button("Stay signed in", dialog()).click();
  await wait(0);
  server.on(SESSION, session({ idleMin: 30 }));      // another tab
  await wait(30_000);
  expect(dialog().open).toBe(false);
  held.resolve();
  await wait(200);
  expect(dialog().open).toBe(false);
  expect(region("say")).toBe("You are still signed in - the portal was used in another tab.");
  expect(region("oops")).toBe("");
});

test("near the 8-hour end, a failed Stay neither reopens the dialog nor offers Stay again", async () => {
  // final review LOW-2: the reopen looked at min(idle end, 8-hour end), and the
  // failure said "Choose Stay signed in again" in the 8-hour notice (no Stay there)
  const held = deferred();
  await signedIn({ [SESSION]: session({ idleMin: 3, untilMin: 3.6 }),
                   [KEEP]: async () => { await held.promise; return { status: 503, body: { detail: "busy" } }; } });
  await wait(MIN + 1000);
  button("Stay signed in", dialog()).click();
  await wait(0);
  server.on(SESSION, session({ idleMin: 30, untilMin: 3.6 - 61 / 60 }));   // another tab; the 8-hour end stays
  await wait(30_000);                        // that poll: the 8-hour end just over 2 minutes away
  await wait(9_000);                         // ... now within them
  held.resolve();
  await wait(200);
  expect(document.getElementById("still-err").textContent).toBe("");
  expect(document.body.textContent).not.toContain('Choose "Stay signed in" again');
  expect(dialog().dataset.end).toBe("absolute");          // if shown, it is the 8-hour notice
});

test("Stay signed in twice at once (Escape while it runs) sends one keepalive", async () => {
  const held = deferred();
  await signedIn({ [SESSION]: session({ idleMin: 3 }),
                   [KEEP]: async () => { await held.promise; return session({ idleMin: 30 })(); } });
  await wait(MIN + 1000);
  button("Stay signed in", dialog()).click();
  await wait(0);
  pressEscape();
  await wait(0);
  held.resolve();
  await wait(200);
  expect(server.sent(KEEP)).toHaveLength(1);
});

test("a Stay answered after the user signed out says nothing over the new screen", async () => {
  const held = deferred();
  await signedIn({ [SESSION]: session({ idleMin: 3 }), [OUT]: { body: { status: "signed_out" } },
                   [KEEP]: async () => { await held.promise; return session({ idleMin: 30 })(); } });
  await wait(MIN + 1000);
  button("Stay signed in", dialog()).click();
  await wait(0);
  button("Sign out", dialog()).click();           // while Stay is on its way
  await wait(200);
  expect(region("say")).toBe("Signed out.");
  held.resolve();
  await wait(200);
  expect(region("say")).toBe("Signed out.");
  expect(document.querySelector("h2").textContent).toBe("How would you like to continue?");
});
