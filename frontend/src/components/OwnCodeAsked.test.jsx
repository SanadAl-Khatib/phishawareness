// The user's word at the gate, 23 December 2026 ("Build it now"): an invitation, a new organisation with its
// administrator's invitation and a new service token need a code of the administrator's OWN authenticator, as the reset
// of someone's two-step sign-in has since Phase 6b. Until now a stolen session could make all three. The field is the
// form's last one; the server asks for the code after every other refusal, so an address that is taken uses none up.
// Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import App from "../App.jsx";
import { confirmNetwork } from "../api.js";
import { announced, authenticator, deferred, fakeServer, inMinutes, signIn } from "../test/server.js";
import { AXE_TEST_MS, expectAccessible } from "../test/axe.js";
import { rulesFor } from "../test/css.js";
import { CODE_FIRST, LOCKED_SAID, OWN_CODE, OWN_CODE_HINT, WRONG, WRONG_SAID, typeOwnCode } from "../test/ownCode.js";
import { checkedAgain } from "../twoStep.js";
import ManageUsers from "./ManageUsers.jsx";
import Organisations from "./Organisations.jsx";
import ServiceTokensPanel from "./integration/ServiceTokensPanel.jsx";

const USERS = "/api/v1/tenants/t1/manage/users";
const TOKENS = "/api/v1/tenants/t1/manage/service-tokens";
const ORGS = "/api/v1/organisations";
const SECRET = "pa_svc_" + "A".repeat(43);
const PAUSE = { status: 401, body: { code: "confirm_again",
  detail: "This sign-in is being used from a network it has not used before. Type the code from your authenticator app to go on." } };
const field = () => screen.getByLabelText(OWN_CODE);
const press = (user, name) => user.click(screen.getByRole("button", { name }));
const alertSays = (text) => waitFor(() => expect(screen.getAllByRole("alert").map((a) => a.textContent)).toContain(text));

const INVITE = { view: <ManageUsers tenantId="t1" currentEmail="admin@example.test" role="org_admin" />,
  reads: { [`GET ${USERS}`]: { body: [] } }, open: "+ Invite user", send: "Send invitation", busy: "Sending...",
  route: `POST ${USERS}`, body: { email: "op2@example.test", role: "operator" },
  fill: (user) => user.type(screen.getByLabelText("Email"), "op2@example.test"),
  kept: () => expect(screen.getByLabelText("Email")).toHaveValue("op2@example.test"),
  made: { status: 201, body: { id: "u9", email: "op2@example.test", role: "operator", status: "invited", outbox: false } },
  done: "Invitation sent to op2@example.test.", taken: "That address already has an account." };
const CREATE = { view: <Organisations orgs={[]} error="" onReload={() => {}} current={null} onOpen={() => {}} />,
  reads: {}, open: "+ New organisation", send: "Create and invite", busy: "Creating...",
  route: `POST ${ORGS}`, body: { name: "Fabrikam", admin_email: "boss@fabrikam.test" },
  fill: async (user) => {
    await user.type(screen.getByLabelText("Name"), "Fabrikam");
    await user.type(screen.getByLabelText("First administrator's email"), "boss@fabrikam.test");
  },
  kept: () => {
    expect(screen.getByLabelText("Name")).toHaveValue("Fabrikam");
    expect(screen.getByLabelText("First administrator's email")).toHaveValue("boss@fabrikam.test");
  },
  made: { status: 201, body: { id: "o3", name: "Fabrikam", outbox: false } },
  done: "Fabrikam created - invitation sent to boss@fabrikam.test.",
  taken: "An organisation with that name already exists." };
const TOKEN = { view: <ServiceTokensPanel tenantId="t1" />, reads: { [`GET ${TOKENS}`]: { body: [] } },
  open: "+ New token", send: "Make token", busy: "Making...",
  route: `POST ${TOKENS}`, body: { name: "Job", scopes: ["events:write"], expires_in_days: 365 },
  fill: async (user) => {
    await user.type(screen.getByLabelText("Name"), "Job");
    await user.click(screen.getByRole("checkbox", { name: "Send events" }));
  },
  kept: () => {
    expect(screen.getByLabelText("Name")).toHaveValue("Job");
    expect(screen.getByRole("checkbox", { name: "Send events" })).toBeChecked();
  },
  made: { status: 201, body: { id: "st9", name: "Job", scopes: ["events:write"], expires_at: "2027-12-01T09:00:00Z",
                               token: SECRET } },
  done: "Token \"Job\" made. Copy it now - you will not see it again.",
  taken: "This organisation has 50 active service tokens already." };

// the form open and filled, all but the code
async function opened(form, answers) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...form.reads, [form.route]: answers });
  render(form.view);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: form.open }));
  await form.fill(user);
  const send = async (code) => {
    if (code) await typeOwnCode(user, code);
    await press(user, form.send);
  };
  return { server, user, send };
}

describe.each([["an invitation", INVITE], ["a new organisation", CREATE], ["a new service token", TOKEN]])(
  "%s asks for a code of your own authenticator", (_, form) => {
    test("the form's last field, its hint tied to it - a one-time code for the browser, on a number pad", async () => {
      await opened(form, form.made);
      const code = field();
      expect(code).toBeRequired();
      expect(code).toHaveAttribute("autocomplete", "one-time-code");
      expect(code).toHaveAttribute("inputmode", "numeric");
      expect(code).toHaveAttribute("maxlength", "64");
      expect(code.getAttribute("aria-describedby").split(" ").map((id) => document.getElementById(id).textContent))
        .toEqual([OWN_CODE_HINT, ""]);                               // ... and to the line of a refusal, empty yet
      expect(code).not.toHaveAttribute("aria-invalid");
      expect([...code.form.querySelectorAll("input, select")].at(-1)).toBe(code);
    });

    test("the code goes with it; made, the form is gone, and opened again it holds no code", async () => {
      const { server, user, send } = await opened(form, form.made);
      await send("123456");
      await announced("status", form.done);
      expect(server.sent(form.route).map((r) => r.json())).toEqual([{ ...form.body, code: "123456" }]);
      expect(screen.queryByLabelText(OWN_CODE)).toBeNull();
      await press(user, form.open);
      expect(field()).toHaveValue("");
    });

    test("a wrong code: said, the field emptied, marked and focused for the next one, all else kept", async () => {
      const held = deferred();
      const { server, user, send } = await opened(form, [WRONG, () => held.promise]);
      await send("000000");
      await alertSays(WRONG_SAID);
      expect(field()).toHaveValue("");
      await waitFor(() => expect(field()).toHaveFocus());
      expect(field()).toHaveAttribute("aria-invalid", "true");
      expect(field()).toHaveAccessibleDescription(`${OWN_CODE_HINT} ${WRONG_SAID}`);
      form.kept();
      expect(localStorage.getItem("phish_session")).not.toBeNull();          // never taken for an ended session
      await send("654321");                                                  // sent again: the refusal and the mark go
      const busy = await screen.findByRole("button", { name: form.busy });
      expect(busy).toHaveAttribute("aria-disabled", "true");
      expect(busy).not.toBeDisabled();
      expect(field()).not.toHaveAttribute("aria-invalid");
      expect(screen.getAllByRole("alert").every((a) => a.textContent === "")).toBe(true);
      await user.type(field(), "{Enter}");                                   // no second request meanwhile
      expect(server.sent(form.route)).toHaveLength(2);
      held.resolve(form.made);
      await announced("status", form.done);
      expect(server.sent(form.route)[1].json().code).toBe("654321");
    });

    test("a code the code to go on used up: not sent again, the field empty and focused, not marked", async () => {
      const app = authenticator();
      const { server, send } = await opened(form, PAUSE);
      server.on("POST /api/v1/auth/session/confirm", (r) => (app.take(r.json().code) ? { body: { status: "ok" } } : WRONG));
      await send("000100");
      await waitFor(() => expect(server.sent(form.route)).toHaveLength(1));
      await confirmNetwork("000100");
      await alertSays(CODE_FIRST);
      expect(field()).toHaveValue("");
      await waitFor(() => expect(field()).toHaveFocus());
      expect(field()).not.toHaveAttribute("aria-invalid");
      expect(field()).toHaveAccessibleDescription(`${OWN_CODE_HINT} ${CODE_FIRST}`);
      form.kept();
      expect(server.sent(form.route)).toHaveLength(1);
      expect(app.misses).toBe(0);
    });

    test("a lock says until when", async () => {
      // the Date at midday, running on (review FX96): a midnight between two reads is two days
      vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
      vi.setSystemTime(new Date(2026, 11, 23, 12, 0, 0));
      onTestFinished(() => vi.useRealTimers());
      const until = inMinutes(14);
      const { send } = await opened(form, { status: 429, headers: { "Retry-After": "840" },
                                            body: { detail: LOCKED_SAID, code: "locked", until } });
      await send("000000");
      await alertSays(`${LOCKED_SAID} Try again after ${checkedAgain(until)}.`);
      form.kept();
      expect(field()).toHaveValue("");              // no code outlives a lock (N3949)
    });

    // chat 77 (N3949): the server may have made it - the same code again would count as a wrong one
    test("no answer at all: the code may have been used, so the field is emptied", async () => {
      const { send } = await opened(form, form.made);
      const fake = globalThis.fetch;
      vi.stubGlobal("fetch", async (url, opts = {}) => {
        if (opts.method === "POST") throw new TypeError("Failed to fetch");
        return fake(url, opts);
      });
      await send("123456");
      await waitFor(() => expect(field()).toHaveValue(""));
      expect(field()).not.toHaveAttribute("aria-invalid");
      form.kept();
    });

    test("a refusal that came before the code was looked at: the code stays, and goes again", async () => {
      const { server, user, send } = await opened(form, [{ status: 409, body: { detail: form.taken } }, form.made]);
      await send("123456");
      await alertSays(form.taken);
      expect(field()).toHaveValue("123456");
      expect(field()).not.toHaveAttribute("aria-invalid");
      expect(screen.getByRole("button", { name: form.send })).toHaveFocus();
      await press(user, form.send);
      await announced("status", form.done);
      expect(server.sent(form.route)[1].json().code).toBe("123456");
    });

    // the email is sent last: the server has taken the code by then
    test("a refusal that came after the code was taken: the field is emptied and focused, not marked", async () => {
      const said = "It could not be sent: the mail server did not accept it (the server log has its reply).";
      const { send } = await opened(form, { status: 502, body: { detail: said } });
      await send("123456");
      await alertSays(said);
      expect(field()).toHaveValue("");
      await waitFor(() => expect(field()).toHaveFocus());
      expect(field()).not.toHaveAttribute("aria-invalid");
      form.kept();
    });

    test("so is a yes that cannot be read: its code was used", async () => {
      const { send } = await opened(form, form.made);
      const fake = globalThis.fetch;
      vi.stubGlobal("fetch", async (url, opts = {}) => (opts.method === "POST"
        ? new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } })
        : fake(url, opts)));
      await send("123456");
      await alertSays("The server did not answer properly (200) - try again in a moment.");
      expect(field()).toHaveValue("");
    });

    test("a focus moved elsewhere meanwhile stays where it was put", async () => {
      const held = deferred();
      const { send } = await opened(form, () => held.promise);
      await send("000000");
      const elsewhere = screen.getByRole("button", { name: "Cancel" });
      elsewhere.focus();
      held.resolve(WRONG);
      await alertSays(WRONG_SAID);
      expect(elsewhere).toHaveFocus();
    });

    test("a form closed drops the code: opened again, its field is empty", async () => {
      const { user } = await opened(form, form.made);
      await typeOwnCode(user, "123456");
      expect(document.body.innerHTML).not.toContain("123456");       // in the field alone (F-c), never in the page's HTML
      await press(user, "Cancel");
      await press(user, form.open);
      expect(field()).toHaveValue("");
      form.kept();
    });

    test("nothing axe finds, a wrong code said and marked", { timeout: AXE_TEST_MS }, async () => {
      const { send } = await opened(form, WRONG);
      await send("000000");
      await alertSays(WRONG_SAID);
      await expectAccessible(document.body, { skip: { region: "a panel drawn alone, without the console's landmarks" } });
    });
  });

test.each([["an invitation", INVITE], ["a new organisation", CREATE]])(
  "%s is not sent without a code, nor with spaces alone", async (_, form) => {
    const { server, user } = await opened(form, form.made);
    const send = screen.getByRole("button", { name: form.send });
    expect(send).toBeDisabled();
    await typeOwnCode(user, "   ");
    expect(send).toBeDisabled();
    await user.type(field(), "123456");
    expect(send).toBeEnabled();
    expect(server.sent(form.route)).toHaveLength(0);
  });

test("the code is written in the code fields' own letters in these forms too, its hint in line with the next field's", () => {
  expect(rulesFor(".form-field .input.mono")).toMatch(/font-family:\s*var\(--mono\)/);
  expect(rulesFor(".form-field .input.mono ~ .field-hint")).toMatch(/margin-top:\s*0\b/);
});

test("a token's form says at the field that the code is missing, as its other problems", async () => {
  const { server, user, send } = await opened(TOKEN, TOKEN.made);
  const said = "Type the code your authenticator app shows now.";
  await send("");
  expect(server.sent(TOKEN.route)).toHaveLength(0);
  expect(field()).toHaveFocus();
  expect(field()).toHaveAttribute("aria-invalid", "true");
  expect(field()).toHaveAccessibleDescription(`${OWN_CODE_HINT} ${said}`);
  await user.type(field(), "1");
  expect(screen.queryByText(said)).toBeNull();
  expect(field()).not.toHaveAttribute("aria-invalid");
});

test("the row's own buttons ask for none: an invitation sent again, a reset link", async () => {
  vi.stubGlobal("confirm", () => true);
  const row = (id, email, status) => ({ id, email, role: "operator", department_scope: null, status, two_step: false,
    created_at: "2026-09-01T10:00:00Z", confirmed: status === "active" });
  const RESEND = `POST ${USERS}/u4/resend-invite`;
  const LINK = `POST ${USERS}/u3/reset-password`;
  const server = fakeServer({ [`GET ${USERS}`]: { body: [row("u3", "op@example.test", "active"),
    row("u4", "new@example.test", "invited")] }, [RESEND]: { body: { sent_to: "new@example.test", outbox: false } },
    [LINK]: { body: { sent_to: "op@example.test", outbox: false } } });
  render(INVITE.view);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Resend invitation" }));
  await announced("status", "Invitation sent again to new@example.test.");
  await press(user, "Send reset link");
  await announced("status", "Reset link sent to op@example.test.");
  expect([server.sent(RESEND)[0].body, server.sent(LINK)[0].body]).toEqual([undefined, undefined]);
  expect(screen.queryByLabelText(OWN_CODE)).toBeNull();
});

// N125 through the console: the invitation paused for this network's code, the question answered over its form
test("an invitation paused for this network's code: the form says why, its field empty and focused", async () => {
  // a network's answer comes while no event is being dispatched (as stepUpConsole, ConfirmNetwork.test.jsx)
  const had = Object.getOwnPropertyDescriptor(window, "event");
  Object.defineProperty(window, "event", { configurable: true, get: () => undefined });
  onTestFinished(() => { if (had) Object.defineProperty(window, "event", had); else delete window.event; });
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const app = authenticator();
  const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (part) => [`GET /api/v1/tenants/t1/dashboard/${part}`, NOT_HERE])),
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, ...INVITE.reads, [INVITE.route]: PAUSE,
    "POST /api/v1/auth/session/confirm": (r) => (app.take(r.json().code) ? { body: { status: "ok" } } : WRONG) });
  render(<App />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("link", { name: "Manage" }));
  await press(user, "Users");
  await user.click(await screen.findByRole("button", { name: INVITE.open }));
  await INVITE.fill(user);
  await typeOwnCode(user, "000100");
  await press(user, INVITE.send);
  const box = await screen.findByRole("dialog", { name: "Type your code to go on" });
  await user.type(within(box).getByLabelText("Code from your authenticator app"), "000100");
  await user.click(within(box).getByRole("button", { name: "Go on" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await alertSays(CODE_FIRST);
  expect(field()).toHaveValue("");
  await waitFor(() => expect(field()).toHaveFocus());
  INVITE.kept();
  expect(server.sent(INVITE.route)).toHaveLength(1);
  expect(app.misses).toBe(0);
});
