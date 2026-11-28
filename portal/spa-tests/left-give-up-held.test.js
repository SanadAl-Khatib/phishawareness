// The reviewer's R2-F1 (R1-F1's give-up, chat 50's third round): the server answers the give-up of a sign-in the page
// left (POST /api/portal/auth/login/cancel) with the browser's unfinished-sign-in cookies removed BY NAME
// (security.clear_pending_cookies) - whatever sign-in they are by the time that answer lands. Sent while a NEWER password
// step of this tab was on its way, its answer removed the newer sign-in's cookies once that one's yes had set them: the
// sign-in the person did not leave was then refused ("This sign-in has ended ..."). Now the give-up is sent only when no
// newer password step of this tab is on its way or has begun a sign-in since: held while one is on its way; sent once
// it ends without beginning one (a refusal, no answer) - with the left one's own proof; never sent once one began (its
// yes replaced the left one's cookies). A password step pressed while the tab's give-up is on its way goes once that
// answer is in. The fake server keeps the cookies as the real one does (they are the browser's: document.cookie).
import { NETWORK, deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const CANCEL = "POST /api/portal/auth/login/cancel";
const CODE = "POST /api/portal/auth/login/code";
const STATE = "GET /api/portal/auth/login/state";
const EMAIL = "ann@example.test";
const STEP = { next: "code", email: EMAIL, expires_at: "2026-11-28T09:05:00+00:00" };
const START = "How would you like to continue?";
const START_AGAIN = "This sign-in has ended - sign in again with your password.";
const NOT_THIS = "This is not the sign-in this browser is in the middle of (missing or invalid CSRF token) - nothing "
  + "was changed.";
const WRONG = { status: 401, body: { detail: "incorrect email or password" } };
let server, page, signedIn, ended;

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
const pending = () => (document.cookie.match(/(?:^|; )portal_pending_csrf=([^;]*)/) || [])[1] || null;
const dropPending = () => { document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/"; };
// a password step's yes: its answer sets the unfinished sign-in's cookie pair (here the readable half)
const yes = (proof) => { document.cookie = `portal_pending_csrf=${proof}; path=/`; return { body: STEP }; };
// the server's cancel: the browser's unfinished sign-in is given up when the request carries ITS proof (`ended`), and
// the answer removes the cookies the request presented, by name - whatever they hold when it lands; another sign-in's
// proof is refused and nothing ends. `gate`: the answer held until it is resolved.
const cancelAt = (gate = null) => async (request) => {
  const jar = pending(), proof = request.headers["X-CSRF-Token"];
  if (jar && proof !== jar) return { status: 403, body: { detail: NOT_THIS, code: "not_this_sign_in" } };
  if (jar) ended.push(proof);
  if (gate) await gate.promise;
  if (jar) dropPending();
  return { body: { status: "cancelled" } };
};
// the server's code step: the browser's unfinished sign-in with its own proof - else refused, as the real one does
const codeStep = (request) => {
  const jar = pending();
  if (!jar) return { status: 401, body: { detail: START_AGAIN, code: "start_again" } };
  if (request.headers["X-CSRF-Token"] !== jar) return { status: 403, body: { detail: NOT_THIS, code: "not_this_sign_in" } };
  dropPending();
  signedIn = true;
  return { body: { user: { id: "u1", email: EMAIL }, signed_in_until: "2026-11-28T17:00:00+00:00" } };
};
function serve(logins, cancel = cancelAt()) {
  signedIn = false;
  ended = [];
  server = portalServer({ [EMP_SESSION]: () => (signedIn ? session()() : signedOut()), ...employeePages(),
                          [LOGIN]: logins, [CANCEL]: cancel, [CODE]: codeStep, [STATE]: { body: STEP } });
  page = loadPortal();
  page.App.boot();
}
function submit(values) {
  for (const [id, v] of Object.entries(values)) $(id).value = v;
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
}
const password = () => submit({ le: EMAIL, lp: "correct horse battery staple" });
// "I'm an employee", the password sent (#1, held), "Back to the start page", "I'm an employee" again: the sign-in form
async function leftAndBack(logins, cancel) {
  serve(logins, cancel);
  page.App.enter("employee");
  await wait(200);
  password();                                                         // sign-in #1: its password step is slow
  await wait(200);
  button("Back to the start page").click();                           // left
  await wait(200);
  page.App.enter("employee");                                         // ... and begun again at once
  await wait(200);
  expect(h2()).toBe("Sign in");
}

describe("a newer password step of this tab on its way: the left one's give-up waits for it", () => {
  test("the newer one's yes began a sign-in: nothing is sent, and that sign-in goes on", async () => {
    const first = deferred(), second = deferred();
    await leftAndBack([() => first.promise, () => second.promise]);
    password();                                                       // sign-in #2, on its way too
    await wait(200);
    first.resolve(yes("proof-1"));                                    // #1's late yes
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);                      // held: #2 is on its way
    second.resolve(yes("proof-2"));                                   // #2's yes: its cookies replace #1's
    await wait(400);
    expect(h2()).toBe("Enter your code");
    expect(server.sent(CANCEL)).toHaveLength(0);                      // nothing to give up any more
    expect(pending()).toBe("proof-2");
    submit({ cs: "123456" });
    await wait(400);
    expect(server.sent(CODE)).toHaveLength(1);
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("proof-2");
    expect(h2()).toBe("My training dashboard");                       // signed in - the sign-in the person chose
    expect($("oops").textContent).toBe("");
  });

  test("the newer one refused: the left one is given up then, with its own proof", async () => {
    const first = deferred(), second = deferred();
    await leftAndBack([() => first.promise, () => second.promise]);
    password();
    await wait(200);
    first.resolve(yes("proof-1"));
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);
    second.resolve(WRONG);                                            // #2 refused: it began nothing
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(ended).toEqual(["proof-1"]);                               // the left sign-in, given up at the server
    expect(pending()).toBeNull();
    expect(h2()).toBe("Sign in");
    expect($("oops").textContent).toBe("incorrect email or password");
  });

  test("the newer one not answered: the left one is given up then", async () => {
    const first = deferred(), second = deferred();
    await leftAndBack([() => first.promise, () => second.promise]);
    password();
    await wait(200);
    first.resolve(yes("proof-1"));
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);
    second.resolve(NETWORK);
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(ended).toEqual(["proof-1"]);
  });

  test("its yes came first (a sign-in began since): nothing is sent for the left one", async () => {
    const first = deferred(), second = deferred();
    await leftAndBack([() => first.promise, () => second.promise]);
    password();
    await wait(200);
    second.resolve(yes("proof-2"));                                   // #2's yes first: its code step
    await wait(400);
    expect(h2()).toBe("Enter your code");
    first.resolve(yes("proof-1"));                                    // then #1's, late
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);
    expect(h2()).toBe("Enter your code");
  });

  test("two left ones and a newer one: the newer refused - only the newest left one is given up", async () => {
    const first = deferred(), second = deferred(), third = deferred();
    await leftAndBack([() => first.promise, () => second.promise, () => third.promise]);
    password();                                                       // #2, left too
    await wait(200);
    button("Back to the start page").click();
    await wait(200);
    page.App.enter("employee");
    await wait(200);
    password();                                                       // #3, on the form
    await wait(200);
    first.resolve(yes("proof-1"));                                    // held: #2 and #3 are on their way
    await wait(400);
    second.resolve(yes("proof-2"));                                   // #2 began: #1's cookies replaced; #2 held for #3
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);
    third.resolve(WRONG);
    await wait(400);
    expect(server.sent(CANCEL).map((r) => r.headers["X-CSRF-Token"])).toEqual(["proof-2"]);
    expect(ended).toEqual(["proof-2"]);
  });

  test("held, it goes with the left one's own proof: another tab's sign-in begun meanwhile is not ended", async () => {
    const first = deferred(), second = deferred();
    await leftAndBack([() => first.promise, () => second.promise]);
    password();
    await wait(200);
    first.resolve(yes("proof-1"));
    await wait(400);
    yes("proof-X");                                                   // another tab's password step: the browser's cookies
    second.resolve(WRONG);
    await wait(400);
    expect(server.sent(CANCEL).map((r) => r.headers["X-CSRF-Token"])).toEqual(["proof-1"]);
    expect(ended).toEqual([]);                                        // refused at the server: nothing ends
    expect(pending()).toBe("proof-X");                                // the other tab's sign-in keeps its cookies
  });

  test("an OLDER left step still on its way does not hold a newer left one's give-up", async () => {
    const first = deferred(), second = deferred();
    await leftAndBack([() => first.promise, () => second.promise]);
    password();                                                       // #2 ...
    await wait(200);
    button("Back to the start page").click();                         // ... left too
    await wait(200);
    second.resolve(yes("proof-2"));                                   // #2's yes first; #1 still on its way
    await wait(400);
    expect(server.sent(CANCEL).map((r) => r.headers["X-CSRF-Token"])).toEqual(["proof-2"]);
    expect(ended).toEqual(["proof-2"]);
    first.resolve(WRONG);
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
  });

  test("the next \"I'm an employee\" while the give-up waits: the sign-in form - the left one is not taken up",
    async () => {
      const first = deferred(), second = deferred();
      await leftAndBack([() => first.promise, () => second.promise]);
      password();                                                     // #2 ...
      await wait(200);
      button("Back to the start page").click();                       // ... left too
      await wait(200);
      first.resolve(yes("proof-1"));                                  // held: #2 is on its way
      await wait(400);
      expect(pending()).toBe("proof-1");                              // the browser still holds #1's cookies
      page.App.enter("employee");
      await wait(400);
      expect(server.sent(STATE)).toHaveLength(0);
      expect(h2()).toBe("Sign in");
      second.resolve(yes("proof-2"));                                 // #2's yes: a sign-in left, nothing newer on its way
      await wait(400);
      expect(server.sent(CANCEL).map((r) => r.headers["X-CSRF-Token"])).toEqual(["proof-2"]);
      expect(ended).toEqual(["proof-2"]);
      expect(h2()).toBe("Sign in");
    });
});

describe("a password step pressed while this tab's give-up is on its way goes once that answer is in", () => {
  test("sent after the cancel's answer - its yes keeps its cookies, and its code goes on", async () => {
    const first = deferred(), second = deferred(), gate = deferred();
    await leftAndBack([() => first.promise, () => second.promise], cancelAt(gate));
    first.resolve(yes("proof-1"));                                    // nothing newer on its way: given up at once
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
    password();                                                       // #2 pressed while the cancel is on its way
    await wait(400);
    expect(server.sent(LOGIN)).toHaveLength(1);                       // ... it waits
    gate.resolve();                                                   // the cancel's answer: the cookies go
    await wait(400);
    expect(server.sent(LOGIN)).toHaveLength(2);                       // ... then it goes
    second.resolve(yes("proof-2"));
    await wait(400);
    expect(h2()).toBe("Enter your code");
    expect(pending()).toBe("proof-2");
    submit({ cs: "123456" });
    await wait(400);
    expect(h2()).toBe("My training dashboard");
  });

  test("the form left during that wait: it is not sent", async () => {
    const first = deferred(), gate = deferred();
    await leftAndBack([() => first.promise], cancelAt(gate));
    first.resolve(yes("proof-1"));
    await wait(400);
    password();
    await wait(200);
    button("Back to the start page").click();
    await wait(200);
    gate.resolve();
    await wait(400);
    expect(server.sent(LOGIN)).toHaveLength(1);
    expect(h2()).toBe(START);
  });

  test("the password it sends is the one typed when \"Sign in\" was pressed", async () => {
    const first = deferred(), second = deferred(), gate = deferred();
    await leftAndBack([() => first.promise, () => second.promise], cancelAt(gate));
    first.resolve(yes("proof-1"));
    await wait(400);
    password();
    await wait(200);
    $("lp").value = "";                                               // the field changed meanwhile
    gate.resolve();
    await wait(400);
    expect(server.sent(LOGIN)[1].json()).toEqual({ email: EMAIL, password: "correct horse battery staple" });
  });
});
