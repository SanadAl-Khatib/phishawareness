// The user's word at the gate, 23 December 2026 ("Build it now"): a new webhook secret, beacon token or portal service
// token needs a code of the administrator's OWN authenticator, as the reset of someone's two-step sign-in has since
// Phase 6b. Until now the browser's own "are you sure?" was all that a stolen session met. Rotate and Generate open a
// dialog that says what the change does and asks for the code. A refusal made nothing: the dialog says it and stays, and
// the rows keep what they show. An answer that cannot be read is a value made: the dialog goes, its row and the alert
// above say it. Only fetch is replaced.
import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import { confirmNetwork } from "../api.js";
import { authenticator, deferred, fakeServer, inMinutes, signIn } from "../test/server.js";
import { AXE_TEST_MS, expectAccessible } from "../test/axe.js";
import { CODE_FIRST, LOCKED_SAID, OWN_CODE, OWN_CODE_HINT, WRONG, WRONG_SAID, answerSecret } from "../test/ownCode.js";
import { checkedAgain } from "../twoStep.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const ROTATE = `POST ${M}/integration/rotate`;
const READ = `GET ${M}/integration`;
const WEBHOOK = "Webhook signing secret";
const PORTAL = "Portal service token";
const UNREAD = "A new value was made, but the server's answer could not be read, so it cannot be shown - the old "
  + "value no longer works. Rotate again to get one you can copy.";
const VALUE = (value) => ({ body: { tenant_id: "t1", field: "webhook_secret", value } });
const rowOf = (label) => screen.getByText(label).closest(".int-row");
const buttonOf = (label) => within(rowOf(label)).getByRole("button", { name: /^(Rotate|Generate) / });

async function integration(answers = NEVER) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const sure = vi.fn(() => true);
  vi.stubGlobal("confirm", sure);
  const server = fakeServer({ [READ]: { body: { tenant_id: "t1",
    webhook_url: "http://api.test/api/v1/webhooks/gophish/t1", beacon_url: "http://api.test/api/v1/beacon?tenant=t1",
    webhook_secret_set: true, ingest_token_set: true, portal_service_token_set: false } },
    [`GET ${M}/integration/status`]: NEVER, [`GET ${M}/integration/entra/status`]: NEVER,
    [`GET ${M}/integration/gophish/status`]: NEVER, [`GET ${M}/service-tokens`]: NEVER, [ROTATE]: answers });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  await screen.findByText(WEBHOOK);
  return { server, sure, user: userEvent.setup() };
}
// the webhook secret's dialog, open
async function asked(answers) {
  const { server, sure, user } = await integration(answers);
  await user.click(buttonOf(WEBHOOK));
  const dialog = screen.getByRole("dialog", { name: "Rotate Webhook signing secret?" });
  return { server, sure, user, dialog, field: within(dialog).getByLabelText(OWN_CODE),
           says: (text) => waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(text)) };
}

describe("a secret's Rotate and Generate ask for a code of your own authenticator", () => {
  test("a dialog says what the change does and asks for the code; the browser's own question is gone", async () => {
    const { server, sure, dialog, field } = await asked();
    expect(dialog).toHaveAccessibleDescription(
      "The old value stops working immediately, and the new value is shown only once.");
    expect(field).toHaveFocus();
    expect(field).toBeRequired();
    expect(field).toHaveAttribute("autocomplete", "one-time-code");
    expect(field).toHaveAttribute("inputmode", "numeric");
    expect(field).toHaveAttribute("maxlength", "64");
    expect(field.getAttribute("aria-describedby").split(" ").map((id) => document.getElementById(id)))
      .toEqual([within(dialog).getByText(OWN_CODE_HINT), within(dialog).getByRole("alert")]);
    expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["Rotate", "Cancel"]);
    expect(within(dialog).getByRole("button", { name: "Rotate" })).toBeDisabled();       // no code yet
    expect(sure).not.toHaveBeenCalled();
    expect(server.sent(ROTATE)).toHaveLength(0);
  });

  test("a value made for the first time: no old value is spoken of", async () => {
    const { server, user } = await integration({ body: { tenant_id: "t1", field: "portal_service_token", value: "pst-1" } });
    await user.click(buttonOf(PORTAL));
    const dialog = screen.getByRole("dialog", { name: "Generate Portal service token?" });
    expect(dialog).toHaveAccessibleDescription("Its value is shown only once.");
    expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["Generate", "Cancel"]);
    await answerSecret(user, PORTAL, "123456");
    expect(await within(rowOf(PORTAL)).findByText("pst-1")).toBeInTheDocument();
    expect(server.sent(ROTATE).map((r) => r.json())).toEqual([{ field: "portal_service_token", code: "123456" }]);
  });

  test("the code goes with it: the dialog goes, the value is in its row, the focus back on its button", async () => {
    const { server, user } = await asked(VALUE("whsec-1"));
    await answerSecret(user, WEBHOOK, "123456");
    expect(await within(rowOf(WEBHOOK)).findByText("whsec-1")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(buttonOf(WEBHOOK)).toHaveFocus();
    expect(server.sent(ROTATE).map((r) => r.json())).toEqual([{ field: "webhook_secret", code: "123456" }]);
    await waitFor(() => expect(server.sent(READ)).toHaveLength(2));
  });

  test("a wrong code: said in the dialog, the field emptied, marked and focused - the next one makes it", async () => {
    const { server, user, field, says } = await asked([WRONG, VALUE("whsec-2")]);
    await answerSecret(user, WEBHOOK, "000000");
    await says(WRONG_SAID);
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(rowOf(WEBHOOK).querySelector(".int-failed")).toBeNull();           // nothing was made: its row says nothing
    expect(server.sent(READ)).toHaveLength(1);
    await answerSecret(user, WEBHOOK, "654321");
    expect(await within(rowOf(WEBHOOK)).findByText("whsec-2")).toBeInTheDocument();
    expect(server.sent(ROTATE).map((r) => r.json().code)).toEqual(["000000", "654321"]);
  });

  test("a code the code to go on used up: not sent again, the dialog says why, its field empty and focused", async () => {
    const app = authenticator();
    const { server, user, field, says } = await asked({ status: 401, body: { detail: "Type the code to go on.",
                                                                            code: "confirm_again" } });
    server.on("POST /api/v1/auth/session/confirm", (r) => (app.take(r.json().code) ? { body: { status: "ok" } } : WRONG));
    await answerSecret(user, WEBHOOK, "000100");
    await waitFor(() => expect(server.sent(ROTATE)).toHaveLength(1));
    await confirmNetwork("000100");
    await says(CODE_FIRST);
    expect(field).toHaveValue("");
    await waitFor(() => expect(field).toHaveFocus());
    expect(server.sent(ROTATE)).toHaveLength(1);
    expect(app.misses).toBe(0);
  });

  test("a lock says until when", async () => {
    // the Date at midday, running on (review FX96): a midnight between two reads is two days
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 11, 23, 12, 0, 0));
    onTestFinished(() => vi.useRealTimers());
    const until = inMinutes(14);
    const { user, says } = await asked({ status: 429, headers: { "Retry-After": "840" },
                                         body: { detail: LOCKED_SAID, code: "locked", until } });
    await answerSecret(user, WEBHOOK, "000000");
    await says(`${LOCKED_SAID} Try again after ${checkedAgain(until)}.`);
  });

  test.each([["Cancel", async (user, dialog) => user.click(within(dialog).getByRole("button", { name: "Cancel" }))],
             ["Escape", async (user, dialog) => { fireEvent.keyDown(dialog, { key: "Escape" }); }]])(
    "%s: nothing is sent, the focus is back on the row's button, and the code typed is forgotten", async (_, leave) => {
      const { server, user, dialog, field } = await asked();
      await user.type(field, "123456");
      await leave(user, dialog);
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(buttonOf(WEBHOOK)).toHaveFocus();
      expect(server.sent(ROTATE)).toHaveLength(0);
      await user.click(buttonOf(WEBHOOK));
      expect(within(screen.getByRole("dialog")).getByLabelText(OWN_CODE)).toHaveValue("");
    });

  test("while the value is made: no second request, no Cancel, no Escape", async () => {
    const held = deferred();
    const { server, user, dialog, field } = await asked(() => held.promise);
    await answerSecret(user, WEBHOOK, "123456");
    const busy = await within(dialog).findByRole("button", { name: "Rotating..." });
    expect(busy).toHaveAttribute("aria-disabled", "true");
    expect(busy).not.toBeDisabled();
    await user.click(busy);
    act(() => { field.form.requestSubmit(); });
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBe(dialog);
    held.resolve(VALUE("whsec-3"));
    expect(await within(rowOf(WEBHOOK)).findByText("whsec-3")).toBeInTheDocument();
    expect(server.sent(ROTATE)).toHaveLength(1);
  });

  test("made with an answer that cannot be read: the dialog goes first, then the alert says it - never while the page "
    + "behind the dialog is still inert; its row's button has the focus and says it too", async () => {
    const { user } = await asked({ body: { tenant_id: "t1", field: "webhook_secret", value: { v: 1 } } });
    const alert = screen.getAllByRole("alert").find((a) => !a.closest("[role='dialog']"));
    // the page at the moment React writes the words (a MutationObserver would come after its effects)
    const heard = [];
    const text = Object.getOwnPropertyDescriptor(Node.prototype, "textContent");
    Object.defineProperty(alert, "textContent", { configurable: true, get() { return text.get.call(this); },
      set(words) {
        if (words) heard.push([words, document.querySelector("[role='dialog']"), alert.closest("[inert]")]);
        text.set.call(this, words);
      } });
    await answerSecret(user, WEBHOOK, "123456");
    await waitFor(() => expect(heard).toEqual([[UNREAD, null, null]]));
    delete alert.textContent;
    expect(buttonOf(WEBHOOK)).toHaveFocus();
    expect(buttonOf(WEBHOOK)).toHaveAccessibleDescription(UNREAD);
  });

  test("nothing axe finds in the dialog, a wrong code said and marked", { timeout: AXE_TEST_MS }, async () => {
    const { user, dialog, says } = await asked(WRONG);
    await answerSecret(user, WEBHOOK, "000000");
    await says(WRONG_SAID);
    await expectAccessible(dialog);
  });
});
