// Phase 9c, K8-a (K8 - PLAN_PHASE9C_BUILD.md 5.7; 5.3's and 5.6's answers as K-c and K-g landed them; SR-11, TR-12,
// N3105, N3106 with N3371, N3104, N3376; decision 15): the AI provider view - the super administrator's screen for the
// install's Claude key. The form (the provider fixed; the model; the key - a password field the password managers
// leave alone, never inside a <form>, write-only, dropped at a return from the browser's cache while not saved; the
// three caps; the organisations allowed; the authenticator code); Save, Remove the key, Test, Sample draft; the
// status. A sample draft shows in our frame (DraftFrame) with its model, cost and time; "Simulated - not written by
// Claude" wherever the simulated provider wrote it, which is offered - never used silently - when Claude's draft is
// not ready. The server's words are read from its own files (the area's test module), so each refusal shown here is
// the sentence the server sends; the caps' bounds and the failure kinds' sentences are pinned to provider.py and
// errors.py. Only fetch is replaced (A1: no accessibility test).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import AIProvider, { BOUNDS, FAILURES, NOT_READY } from "./AIProvider.jsx";
import { SIMULATED } from "./DraftFrame.jsx";
import { dayOf } from "./SignInCountries.jsx";
import { awayNumber, installAway, screenReplaced, showingAccount, uncover } from "../away.js";
import {
  DRAFT, FRESH, GET, ORGS, ORGS_READ, PUT, REMOVE, ROOT, SAMPLE, SAMPLED, SIMULATED_SAMPLE, STATUS, TEST, backend,
  capsRefusals, failureKinds, pyStrings,
} from "../test/aiProvider.js";
import { deferred, fakeServer, signIn } from "../test/server.js";
import { localDateTime } from "../time.js";

installAway();
afterEach(() => screenReplaced());

const KEY = `sk-ant-api03-${"Ab1_-".repeat(18)}`;        // a made-up value of the API key's form (93 characters)
const KEY_FIELD = /^Claude API key/;
const CODE = "Your code from your authenticator app";
const routes = (more = {}) => ({ [GET]: { body: STATUS }, [ORGS_READ]: { body: ORGS }, ...more });
async function shown(more) {
  signIn(ROOT);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer(routes(more));
  render(<AIProvider />);
  await screen.findByRole("heading", { level: 2, name: "Status" });
  return { server, user: userEvent.setup() };
}
const panel = (name) => screen.getByRole("heading", { level: 2, name }).closest(".panel");
const settings = () => panel("Settings");
const tryIt = () => panel("Test and sample draft");
const alertOf = (section) => within(section).getByRole("alert");
const saidIn = (section) => within(section).getByRole("status");
const click = (user, section, name) => user.click(within(section).getByRole("button", { name }));
const field = (section, label) => within(section).getByLabelText(label);
async function retype(user, section, label, text) {
  const input = field(section, label);
  await user.clear(input);
  if (text) await user.type(input, text);
}
const asSent = (server, key) => server.sent(key).map((r) => r.json());
const FORM_AS_IS = { model: "claude-opus-5-5", per_run_cap: 10, daily_draft_cap: 50, daily_cost_cap_cents: 500,
                     tenant_ids: ["t1", "t2"] };
const ROUTES_PY = () => backend("api", "routes_ai_provider.py");

describe("the status", () => {
  test("a key set on a day by someone, the last test, today's counts against the caps, the switch and the breaker, "
    + "who saved it last", async () => {
    await shown();
    const status = panel("Status");
    expect(status).toHaveTextContent("Provider: Claude, by Anthropic.");
    expect(status).toHaveTextContent(`The key: set on ${localDateTime(STATUS.key_set_at)} by root@example.test.`);
    expect(status).toHaveTextContent(`Last test ${localDateTime(STATUS.last_test.at)}: Claude answered in 812 ms with `
      + "Claude Opus 5.5.");
    // 41,250 millionths of a dollar settled, 1,003,860 reserved; the dollar cap 500 cents
    expect(status).toHaveTextContent(`Today (${dayOf("2026-12-20")}, UTC): 3 of 50 drafts, an estimated $0.04 of $5.00 `
      + "spent, and $1.00 held for calls in flight.");
    expect(status).toHaveTextContent("Calls to Claude are allowed on this server (AI_DRAFTS is on).");
    expect(status).toHaveTextContent("The breaker is closed: calls go through.");
    expect(status).toHaveTextContent(`Last saved by root@example.test, ${localDateTime(STATUS.updated_at)}.`);
  });

  test("none yet: no key, no test, nothing today, nobody", async () => {
    await shown({ [GET]: { body: FRESH } });
    const status = panel("Status");
    expect(status).toHaveTextContent("The key: none is set - no call to Claude can be made.");
    expect(status).toHaveTextContent("Not tested yet.");
    expect(status).toHaveTextContent(`Today (${dayOf("2026-12-20")}, UTC): 0 of 50 drafts, an estimated $0.00 of $5.00 `
      + "spent.");
    expect(status).not.toHaveTextContent("Last saved by");
    expect(within(settings()).queryByRole("button", { name: "Remove the key" })).toBeNull();
  });

  test("the switch off and the breaker open are said", async () => {
    await shown({ [GET]: { body: { ...STATUS, drafts_off: true, breaker_open: true } } });
    const status = panel("Status");
    expect(status).toHaveTextContent("Calls to Claude are turned off on this server (AI_DRAFTS): no draft, Test or "
      + "sample draft is sent to Claude. Its operator turns AI_DRAFTS on.");
    expect(status).toHaveTextContent("Claude failed three times in a row, so the breaker stops every call for five "
      + "minutes.");
  });

  test("a failed last test: its status word and what it means (errors.py's sentence)", async () => {
    const failed = { ...STATUS.last_test, ok: false, status: "authentication" };
    await shown({ [GET]: { body: { ...STATUS, last_test: failed } } });
    expect(panel("Status")).toHaveTextContent(`Last test ${localDateTime(STATUS.last_test.at)}: it failed `
      + `(authentication) - ${failureKinds().authentication}`);
  });

  test("a status of another shape is a failed read, said - and Try again reads it again", async () => {
    signIn(ROOT);
    const server = fakeServer(routes({ [GET]: [{ body: { ...STATUS, today: null } }, { body: STATUS }] }));
    const user = userEvent.setup();
    render(<AIProvider />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the AI provider: The server did not "
      + "answer properly (200) - try again in a moment.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("heading", { level: 2, name: "Status" });
    expect(server.sent(GET)).toHaveLength(2);
  });
});

// K8-a-1 (the fourth adversarial check, N3411): a status read again after a call is overtaken by a save or a removal
// that answers first - its late answer must not overwrite the newer status (hooks.useLatest, audit M9)
describe("a status read again that answers late", () => {
  const NO_KEY = { status: 409, body: { detail: failureKinds().no_key } };
  test("after a save that answered first: dropped - the key the save set stays said", async () => {
    const held = deferred();
    const { server, user } = await shown({ [GET]: [{ body: FRESH }, () => held.promise, { body: STATUS }],
                                           [TEST]: NO_KEY, [PUT]: { body: STATUS } });
    await click(user, tryIt(), "Test");                              // refused: the status read again - held
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(saidIn(settings())).toHaveTextContent("Saved. The new key"));
    await act(async () => { held.resolve({ body: FRESH }); });
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 20); }); });
    expect(panel("Status")).toHaveTextContent(`The key: set on ${localDateTime(STATUS.key_set_at)}`);
    expect(within(settings()).getByRole("button", { name: "Remove the key" })).toBeInTheDocument();
  });

  test("after a save of the ticks: dropped - a save of the caps alone then asks for no code and sends none",
    async () => {
      const held = deferred();
      const now = { ...STATUS, ticked: [{ id: "t1", name: "Contoso" }] };
      const { server, user } = await shown({ [GET]: [{ body: STATUS }, () => held.promise, { body: now }],
        [TEST]: { body: { ok: true, ms: 800, model: "claude-opus-5-5", status: "ok" } },
        [PUT]: [{ body: now }, { body: now }] });
      await click(user, tryIt(), "Test");
      await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
      await user.click(await within(settings()).findByRole("checkbox", { name: "Fabrikam" }));
      await user.type(field(settings(), CODE), "123456");
      await click(user, settings(), "Save");
      await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
      await waitFor(() => expect(saidIn(settings())).toHaveTextContent("Saved."));
      await act(async () => { held.resolve({ body: STATUS }); });                 // the old ticks, late
      await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 20); }); });
      await retype(user, settings(), "People in a run", "4");
      await user.type(field(settings(), CODE), "654321");
      await click(user, settings(), "Save");
      await waitFor(() => expect(server.sent(PUT)).toHaveLength(2));
      expect(asSent(server, PUT)[1]).toEqual({ ...FORM_AS_IS, per_run_cap: 4, tenant_ids: ["t1"] });
      expect(field(settings(), CODE)).toHaveValue("654321");                       // not used
    });

  test("one that fails late says nothing over the newer status", async () => {
    const held = deferred();
    const { server, user } = await shown({ [GET]: [{ body: STATUS }, () => held.promise, { body: STATUS }],
                                           [TEST]: NO_KEY, [PUT]: { body: STATUS } });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
    await click(user, settings(), "Save");
    await waitFor(() => expect(saidIn(settings())).toHaveTextContent("Saved."));
    await act(async () => { held.resolve({ status: 500, body: { detail: "late" } }); });
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 20); }); });
    expect(panel("Status")).not.toHaveTextContent("could not be read again");
  });

  test("after a removal that answered first: dropped - no key stays said", async () => {
    const held = deferred();
    const { server, user } = await shown({ [GET]: [{ body: STATUS }, () => held.promise, { body: FRESH }],
                                           [TEST]: NO_KEY, [REMOVE]: { body: FRESH } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Remove the key");
    await waitFor(() => expect(saidIn(settings())).toHaveTextContent("The key was removed."));
    await act(async () => { held.resolve({ body: STATUS }); });
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 20); }); });
    expect(panel("Status")).toHaveTextContent("The key: none is set");
  });

  // k8a-1 (the fifth adversarial check): the removal's answer IS the fresh status - the line that said the one shown
  // was older goes with it, as after a save
  test("after one that failed, a removal's fresh status clears the line that said so", async () => {
    const down = { status: 500, body: { detail: "The database is down." } };
    const { user } = await shown({ [GET]: [{ body: STATUS }, down],
      [TEST]: { body: { ok: true, ms: 800, model: "claude-opus-5-5", status: "ok" } }, [REMOVE]: { body: FRESH } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(panel("Status")).toHaveTextContent("The status could not be read again: The database is "
      + "down."));
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Remove the key");
    await waitFor(() => expect(panel("Status")).toHaveTextContent("The key: none is set"));
    expect(panel("Status")).not.toHaveTextContent("could not be read again");
  });

  test("a refused save reads the status again - the one it overtook is not lost", async () => {
    const held = deferred();
    const counted = { ...STATUS, today: { ...STATUS.today, drafts: 4 } };
    const { server, user } = await shown({ [GET]: [{ body: STATUS }, () => held.promise, { body: counted }],
      [TEST]: { body: { ok: true, ms: 800, model: "claude-opus-5-5", status: "ok" } },
      [PUT]: { status: 403, body: { detail: "That code is not right.", code: "wrong_code" } } });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(server.sent(GET)).toHaveLength(3));
    await waitFor(() => expect(panel("Status")).toHaveTextContent("4 of 50 drafts"));
    await act(async () => { held.resolve({ body: STATUS }); });
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 20); }); });
    expect(panel("Status")).toHaveTextContent("4 of 50 drafts");
  });
});

describe("the key field (SR-11)", () => {
  test("a field of dots the password managers leave alone, not inside a <form> - and the code field a one-time code",
    async () => {
      await shown();
      const key = field(settings(), KEY_FIELD);
      expect(key).toHaveAttribute("type", "text");                    // why: typedSecrets.test.jsx
      expect(key).toHaveAttribute("data-secret");
      expect(key).toHaveAttribute("autocomplete", "off");
      expect(key).toHaveAttribute("spellcheck", "false");
      expect(key).toHaveAttribute("autocapitalize", "off");
      expect(key).toHaveAttribute("data-1p-ignore");
      expect(key).toHaveAttribute("data-lpignore", "true");
      expect(key).toHaveAttribute("data-bwignore");
      expect(key.closest("form")).toBeNull();
      const code = field(settings(), CODE);
      expect(code).toHaveAttribute("autocomplete", "one-time-code");
      expect(code.closest("form")).toBeNull();
    });

  test("never shows a saved key: empty, \"(set - leave blank to keep)\"", async () => {
    await shown();
    const key = field(settings(), KEY_FIELD);
    expect(key).toHaveValue("");
    expect(within(settings()).getByText("(set - leave blank to keep)")).toBeInTheDocument();
  });

  // K-h (N3453): the Console issues API keys linked to a user account too - sk-ant-usr- (seen 20 Dec 2026); the hint
  // names both forms the save takes, as provider.py's KEY_FORM has them
  test("the hint names both forms of an API key: sk-ant-api and two digits, and sk-ant-usr-", async () => {
    await shown();
    const hint = field(settings(), KEY_FIELD).closest(".field").querySelector(".field-hint");
    expect(hint).toHaveTextContent("Write-only: a key saved is never shown again. Only an API key is taken - it starts "
      + "with sk-ant-api and two digits, or with sk-ant-usr-; create one under API keys in the Claude Console.");
    expect(backend("ai", "provider.py")).toMatch(/\nKEY_FORM = re\.compile\(r"sk-ant-\(\?:api\[0-9\]\{2\}\|usr\)-/);
  });

  test("emptied after a save - the key typed is nowhere on the page", async () => {
    const { server, user } = await shown({ [PUT]: { body: STATUS } });
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(saidIn(settings())).toHaveTextContent("Saved. The new key is stored write-only - it is "
      + "never shown again."));
    expect(field(settings(), KEY_FIELD)).toHaveValue("");
    expect(field(settings(), CODE)).toHaveValue("");
    expect(document.body.innerHTML).not.toContain(KEY.slice(13));
    expect(asSent(server, PUT)).toEqual([{ ...FORM_AS_IS, key: KEY, code: "123456" }]);
  });

  test("emptied after a save whose answer cannot be read too - and the status read again", async () => {
    const { server, user } = await shown({ [PUT]: { body: { ...STATUS, key_set: "yes" } } });
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(saidIn(settings())).toHaveTextContent("The save was sent, but the server's answer could "
      + "not be read"));
    expect(field(settings(), KEY_FIELD)).toHaveValue("");
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
  });

  test("kept after a refusal of its form, which is said in the server's words (never quoting it)", async () => {
    const said = pyStrings(ROUTES_PY().replace(/\n {4}provider\.NOT_AN_API_KEY: \(/, "\nNOT_AN_API_KEY = ("),
      "NOT_AN_API_KEY");
    const { user } = await shown({ [PUT]: { status: 422, body: { detail: said } } });
    await user.type(field(settings(), KEY_FIELD), "sk-ant-admin01-made-up");
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(alertOf(settings())).toHaveTextContent(said));
    expect(field(settings(), KEY_FIELD)).toHaveValue("sk-ant-admin01-made-up");
    expect(field(settings(), CODE)).toHaveValue("123456");                 // refused before the code: not used
  });

  // K8-a-2 (the fourth adversarial check, N3410): React writes a controlled input's value into its value ATTRIBUTE -
  // the key would be in the page's HTML (outerHTML, DevTools, a saved copy) and matched by a CSS attribute selector.
  // The field holds it in its value property alone: never in an attribute, never in the serialised page.
  const typeKey = () => userEvent.setup().type(field(settings(), KEY_FIELD), KEY);
  const keyNowhere = () => {
    const body = KEY.slice(13);
    expect(document.body.innerHTML).not.toContain(body);
    const attributes = [...document.querySelectorAll("*")].flatMap((el) => [...el.attributes].map((a) => a.value));
    expect(attributes.filter((v) => v.includes(body))).toEqual([]);
    expect(document.querySelector('input[value^="sk-ant-api"]')).toBeNull();
  };
  test("while typed: the key is in the field's value alone - in no attribute, nowhere in the page's HTML", async () => {
    await shown();
    await typeKey();
    expect(field(settings(), KEY_FIELD).value).toBe(KEY);
    keyNowhere();
  });
  test.each([
    ["a wrong code", { status: 403, body: { detail: "That code is not right.", code: "wrong_code", tries_left: 4 } }],
    ["the published ENCRYPTION_KEY", { status: 409, body: { detail: "This server's ENCRYPTION_KEY is published." } }],
    ["a busy database", { status: 503, body: { detail: "The database is busy - try again." } }],
    ["the answer unread", { body: { ...STATUS, key_set: "yes" } }],
    ["the save answered", { body: STATUS }],
  ])("after %s: the key in no attribute, nowhere in the page's HTML", async (_, answer) => {
    const { server, user } = await shown({ [PUT]: answer });
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
    await waitFor(() => expect(within(settings()).getByRole("button", { name: "Save" })).not.toHaveAttribute(
      "aria-disabled"));
    expect(asSent(server, PUT)[0].key).toBe(KEY);
    keyNowhere();
  });

  test("a key typed and not saved is dropped at a return from the browser's cache, and the field says so", async () => {
    const { user } = await shown();
    await user.type(field(settings(), KEY_FIELD), KEY);
    showingAccount(true);                                            // App says so for a signed-in tab
    const page = (type) => {
      const e = new Event(type);
      Object.defineProperty(e, "persisted", { value: true });
      return e;
    };
    await act(async () => { window.dispatchEvent(page("pagehide")); });
    await act(async () => { window.dispatchEvent(page("pageshow")); });
    await waitFor(() => expect(field(settings(), KEY_FIELD)).toHaveValue(""));
    expect(document.body.innerHTML).not.toContain(KEY.slice(13));
    expect(settings()).toHaveTextContent("The key you typed was not saved, and it is not kept after the page was "
      + "left - paste it again.");
    await act(async () => { uncover(awayNumber()); });
    showingAccount(false);
  });
});

describe("the authenticator code (N3105): a new key, a change of the organisations allowed, the removal", () => {
  test("the model and the caps alone: no code and no key sent - a code typed is not used", async () => {
    const { server, user } = await shown({ [PUT]: { body: STATUS } });
    await user.selectOptions(field(settings(), "Model"), "claude-sonnet-5-5");
    await retype(user, settings(), "People in a run", "4");
    await retype(user, settings(), "Drafts a day", "120");
    await retype(user, settings(), "Dollars a day", "7.5");
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(saidIn(settings())).toHaveTextContent("Saved."));
    expect(asSent(server, PUT)).toEqual([{ model: "claude-sonnet-5-5", per_run_cap: 4, daily_draft_cap: 120,
      daily_cost_cap_cents: 750, tenant_ids: ["t1", "t2"] }]);
    expect(field(settings(), CODE)).toHaveValue("123456");
  });

  test("a new key: asked for the code before anything is sent - then sent with it", async () => {
    const { server, user } = await shown({ [PUT]: { body: STATUS } });
    await user.type(field(settings(), KEY_FIELD), KEY);
    await click(user, settings(), "Save");
    expect(alertOf(settings())).toHaveTextContent("A new key, or a change of the organisations allowed, needs the code "
      + "your authenticator app shows now - type it below.");
    expect(server.sent(PUT)).toHaveLength(0);
    await user.type(field(settings(), CODE), " 654321 ");
    await click(user, settings(), "Save");
    await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
    expect(asSent(server, PUT)[0]).toEqual({ ...FORM_AS_IS, key: KEY, code: "654321" });
  });

  test("a change of the organisations allowed: asked for the code - then sent with the new ticks", async () => {
    const { server, user } = await shown({ [PUT]: { body: STATUS } });
    await user.click(await within(settings()).findByRole("checkbox", { name: "Fabrikam" }));
    await user.click(within(settings()).getByRole("checkbox", { name: "Northwind" }));
    await click(user, settings(), "Save");
    expect(alertOf(settings())).toHaveTextContent("needs the code your authenticator app shows now");
    expect(server.sent(PUT)).toHaveLength(0);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
    expect(asSent(server, PUT)[0]).toEqual({ ...FORM_AS_IS, tenant_ids: ["t1", "t3"], code: "123456" });
  });

  test("ticks changed and changed back: no change - no code", async () => {
    const { server, user } = await shown({ [PUT]: { body: STATUS } });
    const box = await within(settings()).findByRole("checkbox", { name: "Fabrikam" });
    await user.click(box);
    await user.click(box);
    await click(user, settings(), "Save");
    await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
    expect(asSent(server, PUT)[0]).toEqual(FORM_AS_IS);
  });

  test("the removal: asked for the code, then asked to confirm - sent with the code; declined, nothing is sent",
    async () => {
      const { server, user } = await shown({ [REMOVE]: { body: FRESH } });
      await click(user, settings(), "Remove the key");
      expect(alertOf(settings())).toHaveTextContent("Removing the key needs the code your authenticator app shows now "
        + "- type it below.");
      const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
      await user.type(field(settings(), CODE), "123456");
      await click(user, settings(), "Remove the key");
      expect(confirm).toHaveBeenCalledWith("Remove the Claude key? No call to Claude is made until a new key is "
        + "saved.");
      expect(server.sent(REMOVE)).toHaveLength(0);
      await click(user, settings(), "Remove the key");
      await waitFor(() => expect(saidIn(settings())).toHaveTextContent("The key was removed. No call to Claude is made "
        + "until a new key is saved."));
      expect(asSent(server, REMOVE)).toEqual([{ code: "123456" }]);
      expect(field(settings(), CODE)).toHaveValue("");
      expect(panel("Status")).toHaveTextContent("The key: none is set");
    });

  test("a wrong code: the server's words with the tries left - the code emptied, the key kept", async () => {
    const { user } = await shown({ [PUT]: { status: 403, body: { detail: "That code is not right.",
      code: "wrong_code", tries_left: 4 } } });
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(alertOf(settings())).toHaveTextContent("That code is not right. 4 tries left."));
    expect(field(settings(), CODE)).toHaveValue("");
    expect(field(settings(), KEY_FIELD)).toHaveValue(KEY);
  });
});

describe("each refusal's sentence is shown", () => {
  const route = ROUTES_PY();
  // KEY_REFUSED's three sentences, by their kinds
  const keyRefused = Object.fromEntries([...route.matchAll(/\n {4}provider\.([A-Z_]+): \(/g)].map(([, name]) =>
    [name, pyStrings(route.replace(new RegExp(`\\n {4}provider\\.${name}: \\(`), `\n${name} = (`), name)]));
  test("the three kinds of key the save refuses (SR-11)", () => {
    expect(Object.keys(keyRefused).sort()).toEqual(["MALFORMED", "NOT_AN_API_KEY", "SPACES"]);
  });
  test.each([
    ...Object.entries(keyRefused).map(([name, said]) => [name, 422, said]),
    ["PUBLISHED_KEY", 409, pyStrings(route, "PUBLISHED_KEY")],
    ["NOT_AN_ORGANISATION", 422, pyStrings(route, "NOT_AN_ORGANISATION")],
    ["CODE_NEEDED", 422, pyStrings(route, "CODE_NEEDED")],
  ])("the save: %s", async (_, status, said) => {
    const { user } = await shown({ [PUT]: { status, body: { detail: said } } });
    await user.type(field(settings(), KEY_FIELD), KEY);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Save");
    await waitFor(() => expect(alertOf(settings())).toHaveTextContent(said));
  });

  test("the removal with no key there: NO_KEY", async () => {
    const said = pyStrings(ROUTES_PY(), "NO_KEY");
    const { user } = await shown({ [REMOVE]: { status: 409, body: { detail: said } } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await user.type(field(settings(), CODE), "123456");
    await click(user, settings(), "Remove the key");
    await waitFor(() => expect(alertOf(settings())).toHaveTextContent(said));
  });

  // the caps' refusals (caps.py REFUSALS) and the kinds that never leave this PC (errors.py), as the routes send them
  const NOT_SENT = { no_key: 409, key_unreadable: 409, environment: 503, busy: 503 };
  const refusals = () => [
    ...Object.entries(capsRefusals()).filter(([kind]) => kind !== "run_busy").map(([kind, r]) => [kind, r.status,
      r.sentence]),
    ...Object.entries(NOT_SENT).map(([kind, status]) => [kind, status, failureKinds()[kind]]),
  ];
  test("the calls' refusals: each of caps.py's but the run's own, and errors.py's four never sent", () => {
    expect(refusals().map(([kind]) => kind).sort()).toEqual(["breaker", "busy", "calls_busy", "cost_cap",
      "cost_in_flight", "cost_over_cap", "drafts_cap", "environment", "key_unreadable", "no_key", "off"]);
  });
  // a Retry-After past 30 s: the console's call() shows it, never waits for it
  const answer = (status, said) => ({ status, body: { detail: said }, headers: { "Retry-After": "120" } });
  test.each(refusals())("Test: %s", async (_, status, said) => {
    const { user } = await shown({ [TEST]: answer(status, said) });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(alertOf(tryIt())).toHaveTextContent(said));
  });
  test.each(refusals())("Sample draft: %s - and the simulated draft offered", async (_, status, said) => {
    const { user } = await shown({ [SAMPLE]: answer(status, said) });
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(alertOf(tryIt())).toHaveTextContent(said));
    expect(within(tryIt()).getByRole("button", { name: "Show the simulated draft instead" })).toBeInTheDocument();
  });

  test("a breaker refusal in its last seconds: sent once more by the console's call() - never a third", async () => {
    const said = capsRefusals().breaker.sentence;
    const soon = { status: 503, body: { detail: said }, headers: { "Retry-After": "1" } };
    const { server, user } = await shown({ [TEST]: soon });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(alertOf(tryIt())).toHaveTextContent(said), { timeout: 3000 });
    expect(server.sent(TEST)).toHaveLength(2);
  });
});

describe("the caps (N3106, N3371)", () => {
  test("the bounds are provider.py's", () => {
    const text = backend("ai", "provider.py");
    const ceiling = Number(/\nPER_RUN_CEILING = (\d+)/.exec(text)[1]);
    const bounds = /\nBOUNDS = \{([^}]*)\}/.exec(text)[1].replace("PER_RUN_CEILING", String(ceiling));
    const parsed = Object.fromEntries([...bounds.matchAll(/"(\w+)": \((\d+), (\d+)\)/g)]
      .map(([, name, low, high]) => [name, [Number(low), Number(high)]]));
    expect(BOUNDS).toEqual(parsed);
    expect(BOUNDS).toEqual({ per_run_cap: [1, 10], daily_draft_cap: [1, 200], daily_cost_cap_cents: [200, 2000] });
  });

  test("the form says what a draft sets aside, beside the dollar cap's bounds", async () => {
    await shown();
    expect(settings()).toHaveTextContent("From $2.00 to $20.00. The most a draft can cost is set aside before it is "
      + "sent: about $1.00, and more when the events' texts are long.");
  });

  test.each([
    ["People in a run", "0", "People in a run: a whole number from 1 to 10."],
    ["People in a run", "11", "People in a run: a whole number from 1 to 10."],
    ["People in a run", "2.5", "People in a run: a whole number from 1 to 10."],
    ["Drafts a day", "0", "Drafts a day: a whole number from 1 to 200."],
    ["Drafts a day", "201", "Drafts a day: a whole number from 1 to 200."],
    ["Drafts a day", "", "Drafts a day: a whole number from 1 to 200."],
    ["Dollars a day", "1.99", "Dollars a day: an amount from $2.00 to $20.00, in dollars and cents."],
    ["Dollars a day", "20.01", "Dollars a day: an amount from $2.00 to $20.00, in dollars and cents."],
    ["Dollars a day", "5.005", "Dollars a day: an amount from $2.00 to $20.00, in dollars and cents."],
    ["Dollars a day", "five", "Dollars a day: an amount from $2.00 to $20.00, in dollars and cents."],
  ])("%s %j: said, nothing sent", async (label, typed, said) => {
    const { server, user } = await shown({ [PUT]: { body: STATUS } });
    await retype(user, settings(), label, typed);
    await click(user, settings(), "Save");
    expect(alertOf(settings())).toHaveTextContent(said);
    expect(server.sent(PUT)).toHaveLength(0);
  });

  test.each([["1", "1", "2", 200], ["10", "200", "20.00", 2000], [" 3 ", "50", " 2.5 ", 250]])(
    "the edges are taken: %j people, %j drafts, $%j", async (people, drafts, dollars, cents) => {
      const { server, user } = await shown({ [PUT]: { body: STATUS } });
      await retype(user, settings(), "People in a run", people);
      await retype(user, settings(), "Drafts a day", drafts);
      await retype(user, settings(), "Dollars a day", dollars);
      await click(user, settings(), "Save");
      await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
      expect(asSent(server, PUT)[0]).toEqual({ ...FORM_AS_IS, per_run_cap: Number(people),
        daily_draft_cap: Number(drafts), daily_cost_cap_cents: cents });
    });

  test("the form is filled from the saved values - the dollars from the cents", async () => {
    await shown({ [GET]: { body: { ...STATUS, per_run_cap: 3, daily_draft_cap: 80, daily_cost_cap_cents: 1250,
      model: "claude-sonnet-5-5" } } });
    expect(field(settings(), "People in a run")).toHaveValue("3");
    expect(field(settings(), "Drafts a day")).toHaveValue("80");
    expect(field(settings(), "Dollars a day")).toHaveValue("12.50");
    expect(field(settings(), "Model")).toHaveValue("claude-sonnet-5-5");
  });
});

describe("the organisations allowed", () => {
  test("a tick for each of the super administrator's organisations, the allowed ones ticked", async () => {
    await shown();
    const boxes = await within(settings()).findAllByRole("checkbox");
    expect(boxes.map((b) => [b.closest("label").textContent.trim(), b.checked])).toEqual([["Contoso", true],
      ["Fabrikam", true], ["Northwind", false]]);
  });

  test("their list cannot be read: the allowed ones said, kept as they are - a save needs no code", async () => {
    const { server, user } = await shown({ [ORGS_READ]: { status: 500, body: { detail: "The list failed." } },
                                           [PUT]: { body: STATUS } });
    await waitFor(() => expect(settings()).toHaveTextContent("Couldn't load the organisations: The list failed."));
    expect(settings()).toHaveTextContent("Allowed now: Contoso, Fabrikam.");
    expect(within(settings()).queryAllByRole("checkbox")).toHaveLength(0);
    await click(user, settings(), "Save");
    await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
    expect(asSent(server, PUT)[0]).toEqual(FORM_AS_IS);
  });
});

describe("Test", () => {
  test("Claude answered: said with the time and the model - and the status read again", async () => {
    const { server, user } = await shown({ [TEST]: { body: { ok: true, ms: 1430, model: "claude-opus-5-5",
                                                             status: "ok" } } });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(saidIn(tryIt())).toHaveTextContent("Claude answered in 1.4 s with Claude Opus 5.5."));
    expect(asSent(server, TEST)).toEqual([{}]);
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));
  });

  test("a call that reached Anthropic and failed: its kind and what it means", async () => {
    const { user } = await shown({ [TEST]: { body: { ok: false, ms: 140, model: "claude-opus-5-5",
                                                     status: "authentication" } } });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(alertOf(tryIt())).toHaveTextContent("The test reached Anthropic and failed "
      + `(authentication): ${failureKinds().authentication}`));
  });

  // R11's browser run without internet (F-d, item 4): "The test reached Anthropic and failed (network): Claude could not
  // be reached". Which kinds had an answer of Anthropic's is errors.py's: not this PC's own (`sent=False`), nor the two
  // failures of the SDK that carry no HTTP status - no connection, and no answer in time, where nobody knows
  const unanswered = () => {
    const text = backend("ai", "errors.py");
    const word = (name) => new RegExp(`\\n${name} = "([a-z_]+)"`).exec(text)[1];
    const own = [...text.matchAll(/\n {4}([A-Z_]+): Kind\((?:(?!Kind\()[\s\S])*?sent=False\)/g)].map(([, name]) => name);
    const noStatus = [...text.matchAll(/return AIError\((\w+), retries_taken=/g)].map(([, name]) => name);
    return { own: own.map(word), noStatus: noStatus.map(word) };
  };

  test("no internet: the test failed and why - never that it reached Anthropic", async () => {
    const { user } = await shown({ [TEST]: { body: { ok: false, ms: 2100, model: "claude-opus-5-5",
                                                     status: "network" } } });
    await click(user, tryIt(), "Test");
    await waitFor(() => expect(alertOf(tryIt()).textContent).toBe(
      "The test failed (network): Claude could not be reached - check this PC's internet connection."));
  });

  test("each kind of failure: \"reached Anthropic\" exactly when Anthropic answered", async () => {
    const { own, noStatus } = unanswered();
    expect([own, noStatus]).toEqual([["no_key", "key_unreadable", "environment", "busy"], ["timeout", "network"]]);
    const kinds = Object.keys(failureKinds());
    const { server, user } = await shown();
    for (const kind of kinds) {
      server.on(TEST, { body: { ok: false, ms: 140, model: "claude-opus-5-5", status: kind } });
      await click(user, tryIt(), "Test");
      const said = [...own, ...noStatus].includes(kind) ? "The test failed" : "The test reached Anthropic and failed";
      await waitFor(() => expect(alertOf(tryIt()).textContent).toBe(`${said} (${kind}): ${failureKinds()[kind]}`));
    }
  });

  test("the failure kinds' sentences are errors.py's", () => {
    expect(FAILURES).toEqual(failureKinds());
  });
});

describe("Sample draft (decision 38's smoke call, N3104)", () => {
  test("Claude's draft in our frame - its sender the draft's sender role, no address, no link; the models, the "
    + "attempts, the cost, the time and the red flags; not labelled", async () => {
    const { server, user } = await shown({ [SAMPLE]: { body: SAMPLED } });
    await user.selectOptions(field(tryIt(), "Model for the sample draft"), "claude-sonnet-5-5");
    await click(user, tryIt(), "Sample draft");
    const frame = await waitFor(() => {
      const found = tryIt().querySelector(".draft-frame");
      expect(found).not.toBeNull();
      return found;
    });
    expect(asSent(server, SAMPLE)).toEqual([{ model: "claude-sonnet-5-5" }]);
    expect([...frame.querySelectorAll("dd, p")].map((el) => el.textContent)).toEqual([DRAFT.sender_role, DRAFT.subject,
      DRAFT.greeting, ...DRAFT.paragraphs, DRAFT.button_label, DRAFT.sign_off]);
    expect(within(frame).queryByRole("link")).toBeNull();
    expect(frame).not.toHaveTextContent(SIMULATED);
    const out = tryIt();
    expect(out).toHaveTextContent("Asked of Claude Opus 5.5; served by Claude Opus 5.");
    expect(out).toHaveTextContent("Estimated cost $0.0268, 14.3 s. Stop reason: end_turn.");
    expect(out).toHaveTextContent("message on claude-opus-5-5: 1200 tokens in, 0 out");
    expect(out).toHaveTextContent("fallback_message on claude-opus-5: 1200 tokens in, 640 out");
    expect(out).toHaveTextContent("Its red flags: An urgent deadline; A generic greeting.");
    expect(within(out).queryByRole("button", { name: "Show the simulated draft instead" })).toBeNull();
    await waitFor(() => expect(server.sent(GET)).toHaveLength(2));            // today's counts read again
  });

  test("a model that served and is not offered is called by its name; each attempt keeps the id it was told by",
    async () => {
      const { user } = await shown({ [SAMPLE]: { body: { ...SAMPLED, model_served: "claude-opus-4-8", usage: [
        { type: "fallback_message", model: "claude-opus-4-8", input_tokens: 1200, output_tokens: 640 }] } } });
      await click(user, tryIt(), "Sample draft");
      await waitFor(() => expect(tryIt()).toHaveTextContent("Asked of Claude Opus 5.5; served by Claude Opus 4.8."));
      expect(tryIt()).toHaveTextContent("fallback_message on claude-opus-4-8: 1200 tokens in, 640 out");
    });

  test("the model for the sample starts as the saved one", async () => {
    await shown({ [GET]: { body: { ...STATUS, model: "claude-sonnet-5-5" } } });
    expect(field(tryIt(), "Model for the sample draft")).toHaveValue("claude-sonnet-5-5");
  });

  test("a saved model no longer offered: the form says it is saved, the sample asks an offered one", async () => {
    const { server, user } = await shown({ [GET]: { body: { ...STATUS, model: "claude-opus-4-8" } },
                                           [SAMPLE]: { body: SAMPLED } });
    expect(field(settings(), "Model")).toHaveValue("claude-opus-4-8");
    expect(field(tryIt(), "Model for the sample draft")).toHaveValue("claude-opus-5-5");
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(server.sent(SAMPLE)).toHaveLength(1));
    expect(asSent(server, SAMPLE)).toEqual([{ model: "claude-opus-5-5" }]);
  });

  test("the simulated provider's: labelled in the frame, no cost", async () => {
    const { user } = await shown({ [SAMPLE]: { body: SIMULATED_SAMPLE } });
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(tryIt().querySelector(".draft-frame")).toHaveTextContent(SIMULATED));
    expect(tryIt()).toHaveTextContent("Written by the simulated provider - nothing was sent to Claude.");
    expect(tryIt()).not.toHaveTextContent("Its red flags");
  });

  // the key sitting of 20 December: each of Claude's flags came as a sentence with its stop
  test("red flags that end with a stop: no \".;\" between them, no \"..\" at the end", async () => {
    const flags = ["Pressure to act before a change.", "Urgency.", "A sender nobody knows"];
    const { user } = await shown({ [SAMPLE]: { body: { ...SAMPLED, draft: { ...DRAFT, red_flags: flags } } } });
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(tryIt()).toHaveTextContent("Its red flags: Pressure to act before a change; Urgency; "
      + "A sender nobody knows."));
    expect(tryIt().textContent).not.toMatch(/\.;|\.\./);
  });

  test("labelled by the server alone: labelled", async () => {
    const { user } = await shown({ [SAMPLE]: { body: { ...SAMPLED, label: SIMULATED } } });
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(tryIt().querySelector(".draft-frame")).toHaveTextContent(SIMULATED));
  });

  test("Claude declined: its category said, the simulated draft offered - and shown labelled when asked for",
    async () => {
      const refused = { ...SAMPLED, model_served: "claude-opus-5-5", draft: null, stop_reason: "refusal",
                        refusal_category: "cyber" };
      const { server, user } = await shown({ [SAMPLE]: [{ body: refused }, { body: SIMULATED_SAMPLE }] });
      await click(user, tryIt(), "Sample draft");
      await waitFor(() => expect(tryIt()).toHaveTextContent("Claude declined to write this draft (its category: "
        + "cyber)."));
      expect(tryIt().querySelector(".draft-frame")).toBeNull();
      await click(user, tryIt(), "Show the simulated draft instead");
      await waitFor(() => expect(tryIt().querySelector(".draft-frame")).toHaveTextContent(SIMULATED));
      expect(asSent(server, SAMPLE)).toEqual([{ model: "claude-opus-5-5" },
        { model: "claude-opus-5-5", use: "simulated" }]);
    });

  test.each([
    ["the output gate refused it", { stop_reason: "end_turn", error_kind: "gate_emptied:paragraphs" },
      "The output gate refused Claude's draft (emptied:paragraphs) - a draft it refuses is never shown or sent."],
    ["a stop at the token limit", { stop_reason: "max_tokens", error_kind: "max_tokens" },
      "Claude stopped at its token limit before the draft was finished."],
    ["an answer that is not the draft's form", { error_kind: "not_json" },
      "Claude's answer was not a draft in the form asked for."],
    ["a call that failed", { stop_reason: null, usage: [], model_served: null, error_kind: "timeout" },
      "Claude did not answer in time."],
  ])("%s: said - the simulated draft offered", async (_, change, said) => {
    const { user } = await shown({ [SAMPLE]: { body: { ...SAMPLED, draft: null, ...change } } });
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(tryIt()).toHaveTextContent(said));
    expect(within(tryIt()).getByRole("button", { name: "Show the simulated draft instead" })).toBeInTheDocument();
  });

  test("the simulated provider's with no draft (the gate refused it): said as the simulated one's - nothing offered",
    async () => {
      const { user } = await shown({ [SAMPLE]: { body: { ...SIMULATED_SAMPLE, draft: null,
                                                         error_kind: "gate_emptied:subject" } } });
      await click(user, tryIt(), "Sample draft");
      await waitFor(() => expect(tryIt()).toHaveTextContent("The simulated draft could not be made "
        + "(gate_emptied:subject)."));
      expect(tryIt()).not.toHaveTextContent("Claude's draft");
      expect(within(tryIt()).queryByRole("button", { name: "Show the simulated draft instead" })).toBeNull();
    });

  test("the words for a draft that is not ready name claude.py's reasons", () => {
    const line = /\nMAX_TOKENS, OTHER_STOP, NO_TEXT, NOT_JSON = ([^\n#]+)/.exec(backend("ai", "claude.py"))[1];
    expect(Object.keys(NOT_READY).sort()).toEqual([...line.matchAll(/"(\w+)"/g)].map(([, w]) => w).sort());
  });

  test("a sample whose answer cannot be read: said as asked for", async () => {
    const { user } = await shown({ [SAMPLE]: { body: { ...SAMPLED, usage: null } } });
    await click(user, tryIt(), "Sample draft");
    await waitFor(() => expect(alertOf(tryIt())).toHaveTextContent("The sample draft was asked for, but the server's "
      + "answer could not be read"));
  });
});
