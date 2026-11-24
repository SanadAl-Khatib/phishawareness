// A signed-in person's own Security page (Phase 7a, N17; Gate 1 Q3, Q5): what
// signed in to the account, from where and what the sign-in watch noticed -
// and End, Forget and "This wasn't me". None asks for a code of its own (N11):
// these only take access away. On a network this sign-in has not used they
// wait for the code like every request (the user's Gate 2 answer A2; api.js
// pauses them and sends them again once).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import SecurityPanel from "./SecurityPanel.jsx";
import { getSecurity, setSession, wasntMe } from "../api.js";
import { localDateTime } from "../time.js";
import { deferred, fakeServer, signIn, signInSteps, typeCode } from "../test/server.js";

const PAGE = "GET /api/v1/security";
const END = (id) => `POST /api/v1/security/sessions/${id}/end`;
const FORGET = (id) => `POST /api/v1/security/devices/${id}/forget`;
const WASNT_ME = "POST /api/v1/security/wasnt-me";
const AT = "2026-10-28T08:15:00Z";
const LATER = "2026-10-28T09:40:00Z";
const EARLY = "2026-09-02T07:05:00Z";
const when = localDateTime;
const HERE = { id: "s-here", app: "console", this_one: true, browser: "Firefox", network: "203.0.113.0/24",
               signed_in_at: AT, last_seen_at: LATER };
const FULL = {
  sessions: [
    HERE,
    { id: "s-portal", app: "portal_admin", this_one: false, browser: "Chrome", network: "198.51.100.0/24",
      signed_in_at: EARLY, last_seen_at: AT },
  ],
  unfinished: [{ id: "s-half", app: "console", browser: null, network: null, started_at: LATER }],
  devices: [{ id: "d1", app: "console", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: EARLY,
              last_seen_at: LATER }],
  sign_ins: [
    { app: "console", browser: "Firefox", network: "203.0.113.0/24", at: AT, ended: null },
    { app: "portal_admin", browser: "Chrome", network: "198.51.100.0/24", at: EARLY, ended: "idle" },
  ],
  events: [
    { kind: "new_device", app: "console", browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1 },
    { kind: "heavy_guessing", app: "console", browser: null, network: "192.0.2.0/24", at: EARLY, count: 3 },
  ],
  wrong_passwords: [
    { app: "console", browser: "curl", network: "192.0.2.0/24", at: LATER, count: 7 },
    { app: "portal_admin", browser: "Chrome", network: null, at: EARLY, count: 1 },
  ],
};
const EMPTY = { sessions: [HERE], unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] };
const ENDED_OK = "That sign-in has ended.";
const FORGOTTEN_OK = "That device is forgotten. Its next sign-in counts as a new device.";
const GONE = "No such sign-in or device of yours is still there.";
const REPORTED_HERE = "You said a sign-in wasn't you, so every sign-in to your account has ended - this one too. "
  + "Check your email for the link to choose a new password; it works for 1 hour. Then sign in with your new "
  + "password and your authenticator app.";

function panel(routes = {}, { role = "operator" } = {}) {
  signIn({ email: "op@example.test", role });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [PAGE]: { body: FULL }, ...routes });
  render(<SecurityPanel role={role} />);
  return { server, user: userEvent.setup() };
}
const region = (name) => screen.findByRole("region", { name });
const items = async (name) => within(await region(name)).queryAllByRole("listitem").map((li) => li.textContent);
const itemOf = async (name, text) => within(await region(name)).getAllByRole("listitem")
  .find((li) => li.textContent.includes(text));
const statusRegion = () => screen.getByRole("status");
const alertRegion = () => screen.getByRole("alert");

describe("what the page lists", () => {
  test("the running sign-ins - this one marked and without End, every other one with End", async () => {
    panel();
    expect(screen.getByRole("heading", { level: 2, name: "Security" })).toBeInTheDocument();
    expect(await items("Signed in now")).toEqual([
      `Console - this sign-in Firefox, network 203.0.113.0/24. Signed in ${when(AT)}, last used ${when(LATER)}.`,
      `Portal admin pages Chrome, network 198.51.100.0/24. Signed in ${when(EARLY)}, last used ${when(AT)}.End`,
    ]);
    const here = await itemOf("Signed in now", "this sign-in");
    expect(within(here).queryByRole("button")).toBeNull();          // it ends by signing out
    const end = within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" });
    expect(end).toHaveAccessibleDescription(/^Portal admin pages Chrome, network 198\.51\.100\.0\/24\./);
  });

  // unbulleted lists lose their list role in WebKit (Safari + VoiceOver): each says it (review A5, FX24)
  test("every list says it is a list, though it shows no bullets (FX24)", async () => {
    panel();
    await items("Signed in now");
    const lists = document.querySelectorAll("ul.sec-list");
    expect(lists.length).toBeGreaterThan(1);
    lists.forEach((ul) => expect(ul).toHaveAttribute("role", "list"));
  });

  test("a sign-in waiting for its code - someone typed the password - with End", async () => {
    panel();
    expect(await items("Waiting for a code")).toEqual([
      `Console - waiting for the code Unknown browser, unknown network. Password typed ${when(LATER)}.End`,
    ]);
    expect(within(await region("Waiting for a code")).getByText(/someone knows your password/)).toBeInTheDocument();
  });

  test("the devices of the last 90 days, each with Forget", async () => {
    panel();
    expect(await items("Devices")).toEqual([
      `Firefox - Console Last seen ${when(LATER)}, network 203.0.113.0/24. First seen ${when(EARLY)}.Forget`,
    ]);
  });

  test("the completed sign-ins, and why each one ended", async () => {
    panel();
    expect(await items("Sign-ins")).toEqual([
      `Console - ${when(AT)} Firefox, network 203.0.113.0/24. Still signed in.`,
      `Portal admin pages - ${when(EARLY)} Chrome, network 198.51.100.0/24. Ended after a while without activity.`,
    ]);
  });

  test("what the sign-in watch noticed, in words - with how many times", async () => {
    panel();
    expect(await items("What was noticed")).toEqual([
      `Signed in from a new device Console, Firefox, network 203.0.113.0/24. ${when(AT)}.`,
      `Many wrong passwords within an hour (3 times) Console, unknown browser, network 192.0.2.0/24. ${when(EARLY)}.`,
    ]);
  });

  test("the wrong passwords, per minute, with their counts", async () => {
    panel();
    expect(await items("Wrong passwords")).toEqual([
      `7 wrong passwords Console, from curl, network 192.0.2.0/24. ${when(LATER)}.`,
      `1 wrong password Portal admin pages, from Chrome, unknown network. ${when(EARLY)}.`,
    ]);
  });

  test("an empty list says so", async () => {
    panel({ [PAGE]: { body: EMPTY } });
    expect(within(await region("Waiting for a code")).getByText("No sign-in is waiting for a code.")).toBeInTheDocument();
    expect(within(await region("Devices")).getByText("No devices in the last 90 days.")).toBeInTheDocument();
    expect(within(await region("Sign-ins")).getByText("No sign-ins in the last 90 days.")).toBeInTheDocument();
    expect(within(await region("What was noticed")).getByText("Nothing was noticed in the last 90 days."))
      .toBeInTheDocument();
    expect(within(await region("Wrong passwords")).getByText("No wrong passwords in the last 90 days."))
      .toBeInTheDocument();
    expect(await items("Waiting for a code")).toEqual([]);
  });

  const event = (kind, count = 1) => ({ ...EMPTY, events: [{ kind, app: "console", browser: "Firefox",
                                                              network: null, at: AT, count }] });
  test.each([
    ["new_device", "Signed in from a new device"],
    ["new_network", "Signed in from a new network"],
    ["copied_device", "Signed in with a device cookie copied from another browser"],
    ["tries_used_up", "Your password was typed, then too many wrong codes"],
    ["code_lock", "Code checks were locked after too many wrong codes"],
    ["different_browser", "A sign-in was used from another browser and was ended"],
    ["network_code_failed", "Wrong codes were typed from a new network - the sign-in was ended"],
    ["wasnt_me", "You said a sign-in wasn't you"],
    ["wasnt_me_mail_failed", "The link to choose a new password could not be sent"],     // FX27
    ["device_forgotten", "A device was forgotten"],
    ["unfinished", "Your password was typed - then the sign-in stopped"],
    ["bad_code", "Your password was typed - then a wrong code"],
    ["network_paused", "Your sign-in was asked for the code on a new network"],
    ["heavy_guessing", "Many wrong passwords within an hour"],
    ["a_kind_from_a_later_version", "Something about your sign-ins was noticed"],
  ])("the event %s reads as words", async (kind, words) => {
    panel({ [PAGE]: { body: event(kind) } });
    expect(await items("What was noticed")).toEqual([`${words} Console, Firefox, unknown network. ${when(AT)}.`]);
  });

  // Gate 2, G2-F 2: the server says whether that sign-in can still be completed (`waiting`)
  const unfinished = (waiting) => ({ ...EMPTY, events: [{ ...event("unfinished").events[0],
                                                          ...(waiting === undefined ? {} : { waiting }) }] });
  test.each([
    [true, "Your password was typed - the sign-in is waiting for its code"],
    [false, "Your password was typed - then the sign-in stopped"],
    [undefined, "Your password was typed - then the sign-in stopped"],        // an older server: as before
  ])("a sign-in whose `waiting` is %s reads as it stands", async (waiting, words) => {
    panel({ [PAGE]: { body: unfinished(waiting) } });
    expect(await items("What was noticed")).toEqual([`${words} Console, Firefox, unknown network. ${when(AT)}.`]);
  });

  test("only an unfinished sign-in can be waiting", async () => {
    panel({ [PAGE]: { body: { ...EMPTY, events: [{ ...event("bad_code").events[0], waiting: true }] } } });
    expect(await items("What was noticed")).toEqual([
      `Your password was typed - then a wrong code Console, Firefox, unknown network. ${when(AT)}.`]);
  });

  const signInThat = (ended) => ({ ...EMPTY, sign_ins: [{ app: "console", browser: "Firefox", network: null,
                                                          at: AT, ended }] });
  test.each([
    [null, "Still signed in."],
    ["signed_out", "Signed out."],
    ["idle", "Ended after a while without activity."],
    ["expired", "Ended - a sign-in lasts a limited time."],
    ["signed_in_elsewhere", "Ended by a newer sign-in."],
    ["password_changed", "Ended - the password was changed."],
    ["access_changed", "Ended - the account's access was changed."],
    ["removed", "Ended - the account was disabled or removed."],
    ["different_browser", "Ended - it was used from another browser."],
    ["reported", "Ended - you said a sign-in wasn't you."],
    ["ended_by_owner", "Ended from this page."],
    ["network_code_failed", "Ended - wrong codes from a new network."],
    ["a_reason_from_later", "Ended."],
  ])("a sign-in that ended %s says so", async (ended, words) => {
    panel({ [PAGE]: { body: signInThat(ended) } });
    expect(await items("Sign-ins")).toEqual([`Console - ${when(AT)} Firefox, unknown network. ${words}`]);
  });

  test("a page that cannot load says why - and Try again asks again", async () => {
    const { server, user } = panel({ [PAGE]: [{ status: 500, body: { detail: "The database is away." } },
                                             { body: FULL }] });
    await waitFor(() => expect(alertRegion()).toHaveTextContent("Could not load your sign-ins: The database is away."));
    expect(screen.queryByRole("region", { name: "Signed in now" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByRole("heading", { name: "Security" })).toHaveFocus();     // the button went
    expect(await items("Signed in now")).toHaveLength(2);
    expect(alertRegion()).toBeEmptyDOMElement();
    expect(server.sent(PAGE)).toHaveLength(2);
  });

  test("an answer without its six lists is no page", async () => {
    signIn({ email: "op@example.test", role: "operator" });
    const { wrong_passwords: _, ...partial } = FULL;
    fakeServer({ [PAGE]: { body: partial } });
    await expect(getSecurity()).rejects.toThrow("The server did not answer properly (200) - try again in a moment.");
  });
});

describe("End and Forget", () => {
  test("End ends that sign-in, says so and lists again - the focus goes to what was said", async () => {
    const after = { ...FULL, sessions: [HERE] };
    const { server, user } = panel({ [PAGE]: [{ body: FULL }, { body: after }], [END("s-portal")]:
                                     { body: { status: "ended" } } });
    await user.click(within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" }));
    await waitFor(() => expect(statusRegion()).toHaveTextContent(ENDED_OK));
    expect(server.sent(END("s-portal"))).toHaveLength(1);
    expect(server.sent(END("s-portal"))[0].headers["X-CSRF-Token"]).toBe("csrf-1");
    await waitFor(() => expect(screen.queryByText(/^Portal admin pages Chrome/)).toBeNull());
    expect(await items("Signed in now")).toHaveLength(1);
    expect(server.sent(PAGE)).toHaveLength(2);
    expect(statusRegion()).toHaveFocus();
    expect(alertRegion()).toBeEmptyDOMElement();
  });

  test("a sign-in waiting for its code ends the same way", async () => {
    const after = { ...FULL, unfinished: [] };
    const { server, user } = panel({ [PAGE]: [{ body: FULL }, { body: after }], [END("s-half")]:
                                     { body: { status: "ended" } } });
    await user.click(within(await region("Waiting for a code")).getByRole("button", { name: "End" }));
    await waitFor(() => expect(statusRegion()).toHaveTextContent(ENDED_OK));
    expect(server.sent(END("s-half"))).toHaveLength(1);
    expect(await items("Waiting for a code")).toEqual([]);
  });

  test("one that ended meanwhile: the server's sentence, the list again, the focus on the sentence", async () => {
    const after = { ...FULL, sessions: [HERE] };
    const { server, user } = panel({ [PAGE]: [{ body: FULL }, { body: after }], [END("s-portal")]:
                                     { status: 404, body: { detail: GONE } } });
    await user.click(within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" }));
    await waitFor(() => expect(alertRegion()).toHaveTextContent(GONE));
    expect(alertRegion()).toHaveFocus();
    await waitFor(() => expect(server.sent(PAGE)).toHaveLength(2));
    expect(await items("Signed in now")).toHaveLength(1);
    expect(statusRegion()).toBeEmptyDOMElement();
  });

  test("a refusal of another kind is said and the list stays as it was", async () => {
    const { server, user } = panel({ [END("s-portal")]: { status: 500, body: { detail: "Something broke." } } });
    await user.click(within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" }));
    await waitFor(() => expect(alertRegion()).toHaveTextContent("Something broke."));
    expect(alertRegion()).toHaveFocus();
    expect(server.sent(PAGE)).toHaveLength(1);
    expect(await items("Signed in now")).toHaveLength(2);
  });

  test("Forget forgets that device and says what that means", async () => {
    const after = { ...FULL, devices: [] };
    const { server, user } = panel({ [PAGE]: [{ body: FULL }, { body: after }], [FORGET("d1")]:
                                     { body: { status: "forgotten" } } });
    await user.click(within(await region("Devices")).getByRole("button", { name: "Forget" }));
    await user.click(within(screen.getByRole("dialog", { name: "Forget this device?" }))
      .getByRole("button", { name: "Yes, forget it" }));                    // it asks first (Gate 2 C3)
    await waitFor(() => expect(statusRegion()).toHaveTextContent(FORGOTTEN_OK));
    expect(server.sent(FORGET("d1"))).toHaveLength(1);
    expect(server.sent(FORGET("d1"))[0].headers["X-CSRF-Token"]).toBe("csrf-1");
    expect(await items("Devices")).toEqual([]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(statusRegion()).toHaveFocus();
  });

  test("one action at a time: while one is on its way, the others wait", async () => {
    const held = deferred();
    const { server, user } = panel({ [END("s-portal")]: () => held.promise.then(() => ({ body: { status: "ended" } })),
                                     [FORGET("d1")]: { body: { status: "forgotten" } } });
    const end = within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" });
    await user.click(end);
    await waitFor(() => expect(end).toHaveTextContent("Ending..."));
    const forget = within(await region("Devices")).getByRole("button", { name: "Forget" });
    expect(forget).toHaveAttribute("aria-disabled", "true");
    await user.click(forget);
    await user.click(end);
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
    expect(server.sent(END("s-portal"))).toHaveLength(1);
    held.resolve();
    await waitFor(() => expect(statusRegion()).toHaveTextContent(ENDED_OK));
  });
});

// Forget asks first (the user's Gate 2 answer C3 - N101 amended); End stays one click.
describe("Forget asks first (Gate 2 C3)", () => {
  const ROW = `Firefox - Console Last seen ${when(LATER)}, network 203.0.113.0/24. First seen ${when(EARLY)}.`;
  const SAID = [
    "Its next sign-in counts as a new device, and you get an email about it (at most one a day for the same "
      + "browser).",
    "A sign-in running on it now is not ended.",
  ];
  const UNDONE = "This cannot be undone.";
  const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
  async function asking(routes) {
    const ctx = panel(routes);
    const forget = within(await region("Devices")).getByRole("button", { name: "Forget" });
    await ctx.user.click(forget);
    const dialog = screen.getByRole("dialog", { name: "Forget this device?" });
    return { ...ctx, forget, dialog, yes: within(dialog).getByRole("button", { name: "Yes, forget it" }) };
  }

  test("Forget opens a dialog that says which device and what happens - nothing is sent yet", async () => {
    const { server, dialog } = await asking();
    expect(within(dialog).getByText(/^Firefox - Console/).closest("p").textContent).toBe(ROW);
    expect(within(dialog).getAllByRole("listitem").map((li) => li.textContent)).toEqual(SAID);
    expect(within(dialog).getByText(UNDONE)).toBeInTheDocument();
    expect(dialog).toHaveAccessibleDescription(expect.stringContaining(SAID[0]));
    expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["Cancel", "Yes, forget it"]);
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();      // not the button that acts
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
  });

  test.each([
    ["Cancel", (user, dialog) => user.click(within(dialog).getByRole("button", { name: "Cancel" }))],
    ["Escape", (user) => user.keyboard("{Escape}")],
  ])("%s closes it: nothing sent, the focus back on the row's Forget", async (_, close) => {
    const { server, user, forget, dialog } = await asking();
    await close(user, dialog);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(forget).toHaveFocus();
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
    expect(await items("Devices")).toHaveLength(1);
  });

  test("Yes: one request; the dialog closes, the lists again, what was done is said and focused", async () => {
    const { server, user, yes } = await asking({ [PAGE]: [{ body: FULL }, { body: { ...FULL, devices: [] } }],
                                                 [FORGET("d1")]: { body: { status: "forgotten" } } });
    await user.click(yes);
    await waitFor(() => expect(statusRegion()).toHaveTextContent(FORGOTTEN_OK));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.sent(FORGET("d1"))).toHaveLength(1);
    expect(server.sent(PAGE)).toHaveLength(2);
    expect(await items("Devices")).toEqual([]);
    expect(statusRegion()).toHaveFocus();
  });

  test("while it is on its way: busy, and a second press, Cancel or Escape sends and closes nothing", async () => {
    const held = deferred();
    const { server, user, dialog, yes } = await asking({
      [FORGET("d1")]: () => held.promise.then(() => ({ body: { status: "forgotten" } })) });
    await user.click(yes);
    await waitFor(() => expect(yes).toHaveTextContent("Forgetting..."));
    expect(yes).toHaveAttribute("aria-disabled", "true");
    await user.click(yes);
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog", { name: "Forget this device?" })).toBe(dialog);
    expect(server.sent(FORGET("d1"))).toHaveLength(1);
    held.resolve();
    await waitFor(() => expect(statusRegion()).toHaveTextContent(FORGOTTEN_OK));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test.each([
    ["busy (503)", BUSY, "The server is busy - try again in a moment."],
    ["refused otherwise (500)", { status: 500, body: { detail: "Something broke." } }, "Something broke."],
  ])("%s: the dialog stays, says why with the focus on it - and Yes can be pressed again", async (_, answer, words) => {
    const { server, user, dialog, yes } = await asking({ [FORGET("d1")]: [answer, { body: { status: "forgotten" } }] });
    await user.click(yes);
    const said = within(dialog).getByRole("alert");
    await waitFor(() => expect(said).toHaveTextContent(words));
    expect(said).toHaveFocus();
    expect(yes).toHaveTextContent("Yes, forget it");
    expect(yes).not.toHaveAttribute("aria-disabled");
    expect(server.sent(PAGE)).toHaveLength(1);
    await user.click(yes);
    await waitFor(() => expect(statusRegion()).toHaveTextContent(FORGOTTEN_OK));
    expect(server.sent(FORGET("d1"))).toHaveLength(2);
  });

  test("gone already (404): the dialog closes, the server's sentence in the page with the focus, the lists again",
    async () => {
      const { server, user, yes } = await asking({ [PAGE]: [{ body: FULL }, { body: { ...FULL, devices: [] } }],
                                                   [FORGET("d1")]: { status: 404, body: { detail: GONE } } });
      await user.click(yes);
      await waitFor(() => expect(alertRegion()).toHaveTextContent(GONE));
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(alertRegion()).toHaveFocus();
      await waitFor(() => expect(server.sent(PAGE)).toHaveLength(2));
      expect(await items("Devices")).toEqual([]);
      expect(statusRegion()).toBeEmptyDOMElement();
    });

  test("End stays one click", async () => {
    const { server, user } = panel({ [END("s-portal")]: { body: { status: "ended" } } });
    await user.click(within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(server.sent(END("s-portal"))).toHaveLength(1));
  });

  test("Forget waits while an End is on its way - no dialog opens", async () => {
    const held = deferred();
    const { server, user } = panel({ [END("s-portal")]: () => held.promise.then(() => ({ body: { status: "ended" } })) });
    await user.click(within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" }));
    await user.click(within(await region("Devices")).getByRole("button", { name: "Forget" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    held.resolve();
    await waitFor(() => expect(statusRegion()).toHaveTextContent(ENDED_OK));
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
  });
});

describe("This wasn't me", () => {
  const POINTS = [
    "Every sign-in to your account ends - this one too.",
    "Your password stops working. A link to choose a new one goes to your email address - it works for 1 hour.",
    "Your unused recovery codes are cancelled.",
    "Every device is forgotten.",
  ];
  const opened = async (routes, options) => {
    const { server, user } = panel(routes, options);
    const button = await screen.findByRole("button", { name: "This wasn't me" });
    await user.click(button);
    const dialog = screen.getByRole("dialog", { name: "Report a sign-in that wasn't you?" });
    return { server, user, button, dialog };
  };

  test("a dialog says plainly what happens; Cancel closes it and the focus comes back", async () => {
    const { server, user, button, dialog } = await opened();
    // the focus starts on Cancel - not on the button that cannot be undone
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(within(dialog).getAllByRole("listitem").map((li) => li.textContent))
      .toEqual([...POINTS, "Your administrators are told."]);
    expect(dialog).toHaveAccessibleDescription(expect.stringContaining(POINTS[1]));
    expect(within(dialog).getByText("Your authenticator app keeps working. Without it, an administrator must "
      + "reset your two-step sign-in before you can sign in again.")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button).toHaveFocus();
    expect(server.sent(WASNT_ME)).toHaveLength(0);
  });

  test("Escape closes it too", async () => {
    const { server, user, button } = await opened();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button).toHaveFocus();
    expect(server.sent(WASNT_ME)).toHaveLength(0);
  });

  test("it can be pressed while the lists cannot load", async () => {
    const { user } = panel({ [PAGE]: { status: 500, body: { detail: "The database is away." } } });
    await waitFor(() => expect(alertRegion()).toHaveTextContent("The database is away."));
    await user.click(screen.getByRole("button", { name: "This wasn't me" }));
    expect(screen.getByRole("dialog", { name: "Report a sign-in that wasn't you?" })).toBeInTheDocument();
  });

  test("the super administrator has no administrators to tell - and no administrator to reset the app", async () => {
    const { dialog } = await opened({}, { role: "super_admin" });
    expect(within(dialog).getAllByRole("listitem").map((li) => li.textContent)).toEqual(POINTS);
    expect(within(dialog).getByText("Your authenticator app keeps working. Without it, two-step sign-in must be "
      + "reset on the server before you can sign in again.")).toBeInTheDocument();
  });

  test("a refusal stays in the dialog, the focus goes to it, and it can be pressed again", async () => {
    const { server, user, dialog } = await opened({ [WASNT_ME]: [{ status: 500, body: { detail: "Something broke." } },
                                                                 { body: { status: "reported" } }] });
    const yes = within(dialog).getByRole("button", { name: "Yes, it wasn't me" });
    await user.click(yes);
    const said = within(dialog).getByRole("alert");
    await waitFor(() => expect(said).toHaveTextContent("Something broke."));
    expect(said).toHaveFocus();
    expect(yes).not.toHaveAttribute("aria-disabled");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(server.sent(WASNT_ME)).toHaveLength(1);
    expect(server.sent(WASNT_ME)[0].headers["X-CSRF-Token"]).toBe("csrf-1");
  });

  test("while it is on its way, nothing is sent twice and Cancel waits", async () => {
    const held = deferred();
    const { server, user, dialog } = await opened({
      [WASNT_ME]: () => held.promise.then(() => ({ status: 500, body: { detail: "Something broke." } })) });
    const yes = within(dialog).getByRole("button", { name: "Yes, it wasn't me" });
    await user.click(yes);
    await waitFor(() => expect(yes).toHaveTextContent("Reporting..."));
    expect(yes).toHaveAttribute("aria-disabled", "true");
    await user.click(yes);
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(server.sent(WASNT_ME)).toHaveLength(1);
    held.resolve();
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("Something broke."));
  });

  test("an answer heard after the account has left this tab signs nobody out (review FX3)", async () => {
    signIn({ email: "op@example.test", role: "operator" });
    const held = deferred();
    fakeServer({ [WASNT_ME]: () => held.promise.then(() => ({ body: { status: "reported" } })) });
    const heard = [];
    const listen = (e) => heard.push(e.detail);
    window.addEventListener("phish-unauthorized", listen);
    try {
      const reporting = wasntMe();
      await waitFor(() => expect(fetch).toHaveBeenCalled());
      const next = { email: "next@example.test", role: "operator", tenant_id: "t1", department_scope: null };
      setSession(next);                           // another account signed in at this browser meanwhile
      held.resolve();
      await reporting;
      expect(heard).toEqual([]);
      expect(JSON.parse(localStorage.getItem("phish_session"))).toEqual(next);
    } finally {
      window.removeEventListener("phish-unauthorized", listen);
    }
  });

  test("an answer that is not 'reported' signs nobody out", async () => {
    const { user, dialog } = await opened({ [WASNT_ME]: { body: { status: "something else" } } });
    await user.click(within(dialog).getByRole("button", { name: "Yes, it wasn't me" }));
    await waitFor(() => expect(within(dialog).getByRole("alert"))
      .toHaveTextContent("The server did not answer properly (200) - try again in a moment."));
    expect(localStorage.getItem("phish_session")).not.toBeNull();
  });
});

describe("in the console", () => {
  const dashboard = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
  function consoleFor(routes = {}, profile = { role: "operator", tenant_id: "t1", email: "op@example.test" }) {
    signIn(profile);
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ ...dashboard, "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
                                [PAGE]: { body: FULL }, ...routes });
    render(<App />);
    return { server, user: userEvent.setup() };
  }
  const account = () => within(screen.getByRole("banner")).getByRole("button", { name: "Account" });

  test("the Account view shows the Security panel after two-step sign-in", async () => {
    const { server, user } = consoleFor();
    await user.click(account());
    await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent))
      .toEqual(["Two-step sign-in", "Security"]));
    expect(await items("Signed in now")).toHaveLength(2);
    expect(server.sent(PAGE)).toHaveLength(1);
  });

  test("the super administrator's dialog knows whose account it is", async () => {
    const { user } = consoleFor({ "GET /api/v1/organisations": { body: [] } },
                                { role: "super_admin", tenant_id: null, email: "root@example.test" });
    await user.click(account());
    await user.click(await screen.findByRole("button", { name: "This wasn't me" }));
    const dialog = screen.getByRole("dialog", { name: "Report a sign-in that wasn't you?" });
    expect(within(dialog).queryByText("Your administrators are told.")).toBeNull();
  });

  test("Yes: the console signs out and says what happened, in its own words", async () => {
    const { server, user } = consoleFor({ [WASNT_ME]: { body: { status: "reported" } } });
    await user.click(account());
    await user.click(await screen.findByRole("button", { name: "This wasn't me" }));
    const dialog = screen.getByRole("dialog", { name: "Report a sign-in that wasn't you?" });
    await user.click(within(dialog).getByRole("button", { name: "Yes, it wasn't me" }));
    expect(await screen.findByRole("heading", { name: "You said a sign-in wasn't you" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(REPORTED_HERE));
    expect(screen.getByRole("button", { name: "Sign in again" })).toBeInTheDocument();
    expect(localStorage.getItem("phish_session")).toBeNull();
    expect(server.sent(WASNT_ME)).toHaveLength(1);
  });

  // "This wasn't me" says whether its link went (review SF2, FX27; the server's answer N128 - the portal's
  // page uses the same words)
  const REPORTED_NOT_SENT = "You said a sign-in wasn't you, so every sign-in to your account has ended - this one "
    + "too. The link to choose a new password could not be sent just now - use \"Forgot password?\" in a few "
    + "minutes. Then sign in with your new password and your authenticator app.";
  async function reported(answer) {
    const ctx = consoleFor({ [WASNT_ME]: answer, "POST /api/v1/auth/forgot-password": { status: 202, body: {} } });
    await ctx.user.click(account());
    await ctx.user.click(await screen.findByRole("button", { name: "This wasn't me" }));
    const dialog = screen.getByRole("dialog", { name: "Report a sign-in that wasn't you?" });
    await ctx.user.click(within(dialog).getByRole("button", { name: "Yes, it wasn't me" }));
    expect(await screen.findByRole("heading", { name: "You said a sign-in wasn't you" })).toBeInTheDocument();
    return ctx;
  }

  test("the link sent: the screen says to check the email - nothing more to press (FX27)", async () => {
    await reported({ body: { status: "reported", link: "sent" } });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(REPORTED_HERE));
    expect(screen.queryByRole("button", { name: "Forgot password?" })).toBeNull();
  });

  test("the link not sent: the report stands, and the screen says how to get a link - one press away (FX27)",
    async () => {
      const { user } = await reported({ body: { status: "reported", link: "not_sent" } });
      await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(REPORTED_NOT_SENT));
      expect(localStorage.getItem("phish_session")).toBeNull();          // signed out all the same
      await user.click(screen.getByRole("button", { name: "Forgot password?" }));
      expect(await screen.findByRole("heading", { name: /password/i })).toBeInTheDocument();
      expect(screen.getByLabelText("Email")).toBeInTheDocument();
    });

  // On a network this sign-in has not used (the user's Gate 2 answer A2 - N126 withdrawn): the server
  // pauses End, Forget and "This wasn't me" too; the console asks for the code, then sends them ONCE.
  const CONFIRM = "POST /api/v1/auth/session/confirm";
  const LOGOUT = "POST /api/v1/auth/logout";
  const PAUSED = { status: 401, body: { code: "confirm_again", detail: "This sign-in is being used from a network "
    + "it has not used before. Type the code from your authenticator app to go on." } };
  const asked = () => screen.findByRole("dialog", { name: "Type your code to go on" });
  const said = () => document.querySelector(".sec-panel [role='status']");
  async function goOn(user, box) {
    await user.type(within(box).getByLabelText("Code from your authenticator app"), "123456");
    await user.click(within(box).getByRole("button", { name: "Go on" }));
  }
  test.each([
    ["End", () => itemOf("Signed in now", "Portal"), END("s-portal"), { status: "ended" }, ENDED_OK],
    ["Forget", () => region("Devices"), FORGET("d1"), { status: "forgotten" }, FORGOTTEN_OK],
  ])("%s on a new network: the code first, then it goes once and is said (Gate 2 A2)",
    async (label, where, key, body, words) => {
      const { server, user } = consoleFor({ [key]: [PAUSED, { body }], [CONFIRM]: { body: { status: "ok" } } });
      await user.click(account());
      await user.click(within(await where()).getByRole("button", { name: label }));
      if (label === "Forget") {                                      // it asks first (Gate 2 C3)
        await user.click(within(screen.getByRole("dialog", { name: "Forget this device?" }))
          .getByRole("button", { name: "Yes, forget it" }));
      }
      const box = await asked();
      await waitFor(() => expect(within(box).getByLabelText("Code from your authenticator app")).toHaveFocus());
      expect(server.sent(key)).toHaveLength(1);
      expect(said()).toBeEmptyDOMElement();
      await goOn(user, box);
      await waitFor(() => expect(said()).toHaveTextContent(words));
      expect(said()).toHaveFocus();
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(server.sent(CONFIRM)).toHaveLength(1);
      expect(server.sent(key)).toHaveLength(2);
      expect(server.sent(PAGE)).toHaveLength(2);                   // the lists read again
      await new Promise((r) => setTimeout(r, 50));
      expect(server.sent(key)).toHaveLength(2);                    // once - never again
    });

  test("This wasn't me on a new network: the code is asked above its dialog, then the report goes once (Gate 2 A2)",
    async () => {
      const { server, user } = consoleFor({ [WASNT_ME]: [PAUSED, { body: { status: "reported", link: "sent" } }],
                                            [CONFIRM]: { body: { status: "ok" } } });
      await user.click(account());
      await user.click(await screen.findByRole("button", { name: "This wasn't me" }));
      const report = screen.getByRole("dialog", { name: "Report a sign-in that wasn't you?" });
      await user.click(within(report).getByRole("button", { name: "Yes, it wasn't me" }));
      const box = await asked();
      const code = within(box).getByLabelText("Code from your authenticator app");
      await waitFor(() => expect(code).toHaveFocus());
      expect(report.closest("[inert]")).not.toBeNull();             // the report's dialog waits below
      expect(box.closest("[inert]")).toBeNull();
      await user.keyboard("{Escape}");                               // the question's - the report stays too
      expect(screen.getByRole("dialog", { name: "Type your code to go on" })).toBe(box);
      expect(report.isConnected).toBe(true);
      expect(code).toHaveFocus();
      for (let i = 0; i < 4; i += 1) {
        await user.tab();
        expect(box.contains(document.activeElement)).toBe(true);     // Tab stays in the question
      }
      expect(server.sent(WASNT_ME)).toHaveLength(1);
      await goOn(user, box);
      expect(await screen.findByRole("heading", { name: "You said a sign-in wasn't you" })).toBeInTheDocument();
      await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(REPORTED_HERE));
      expect(server.sent(CONFIRM)).toHaveLength(1);
      expect(server.sent(WASNT_ME)).toHaveLength(2);
      expect(localStorage.getItem("phish_session")).toBeNull();
    });

  test("a Forget answered after the sign-out says and moves nothing on the signed-out page (Gate 2 C3)",
    async () => {
      const held = deferred();
      const { server, user } = consoleFor({ [FORGET("d1")]: () => held.promise, [LOGOUT]: { status: 204 },
                                            "GET /api/v1/setup/status": { body: { needed: false } } });
      await user.click(account());
      await user.click(within(await region("Devices")).getByRole("button", { name: "Forget" }));
      await user.click(within(screen.getByRole("dialog", { name: "Forget this device?" }))
        .getByRole("button", { name: "Yes, forget it" }));
      await waitFor(() => expect(server.sent(FORGET("d1"))).toHaveLength(1));
      await user.click(within(screen.getByRole("banner")).getByRole("button", { name: "Sign out" }));
      const email = await screen.findByLabelText("Email");
      email.focus();
      held.resolve({ body: { status: "forgotten" } });
      await new Promise((r) => setTimeout(r, 200));
      expect(email).toHaveFocus();
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(screen.queryByText(FORGOTTEN_OK)).toBeNull();
      expect(server.sent(PAGE)).toHaveLength(1);
    });

  // the whole app: End paused for the code, a sign-out from its question, a sign-in typed, the Security page and End again - 0.5 s alone, up to 3.1 s beside three whole suites (FX120b)
  test("signed out while End waits for the code: nothing of it is left for the next sign-in (Gate 2 A2)",
    async () => {
      const profile = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null };
      const { server, user } = consoleFor({ [END("s-portal")]: [PAUSED, { body: { status: "ended" } }],
                                            [LOGOUT]: { status: 204 },
                                            "GET /api/v1/setup/status": { body: { needed: false } } });
      await user.click(account());
      await user.click(within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" }));
      const box = await asked();
      await user.click(within(box).getByRole("button", { name: "Sign out" }));
      expect(await screen.findByLabelText("Password")).toBeInTheDocument();
      for (const [k, answer] of Object.entries(signInSteps(profile))) server.on(k, answer);
      await user.type(screen.getByLabelText("Email"), "op@example.test");
      await user.type(screen.getByLabelText("Password"), "a long passphrase here");
      await user.click(screen.getByRole("button", { name: "Sign in" }));
      await typeCode(user);
      await user.click(await screen.findByRole("button", { name: "Account" }));
      const end = within(await itemOf("Signed in now", "Portal")).getByRole("button", { name: "End" });
      expect(end).toHaveTextContent("End");                          // not busy
      expect(said()).toBeEmptyDOMElement();                          // nothing said of the old one
      expect(server.sent(END("s-portal"))).toHaveLength(1);           // and it was never sent again
      await user.click(end);
      await waitFor(() => expect(said()).toHaveTextContent(ENDED_OK));
      expect(server.sent(END("s-portal"))).toHaveLength(2);
      expect(server.sent(CONFIRM)).toHaveLength(0);
    }, 20_000);
});
