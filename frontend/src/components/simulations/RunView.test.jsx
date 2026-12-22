// Phase 9c, R10-a (R10 (a) - PLAN_PHASE9C_BUILD.md section 7; decisions 4, 15, 34, 42; SR-04, SR-05): one local run -
// draft, approve, send, running, halted or completed. Each state shows the buttons it allows and no other; the events
// are picked before the draft; Claude's draft not ready, or its request refused, is said with the server's words and
// the simulated and kept drafts OFFERED, never used alone; every field of a draft is text; ONE draft is approved, by
// its id; the send needs the person's own tick; Halt and Complete ask first. Only fetch (and confirm) is replaced.
import React from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import Simulations from "../Simulations.jsx";
import RunView from "./RunView.jsx";
import {
  AHEAD_MS, STALE_MS, cameToNone, isDrafting, newest, offeredKind, progress, shownDrafts, standing,
} from "./run.js";
import { APPROVE_UNREAD, DRAFT_UNREAD, SEND_UNREAD } from "../../simApi.js";
import { FAILURES } from "../../draftWords.js";
import { localDate, localDateTime } from "../../time.js";
import { DRAFT, backend, capsRefusals } from "../../test/aiProvider.js";
import {
  APPROVAL, COMPLETED, CONTEXT, CONTEXT_READ, CREATE, FAILED, HALTED, KEPT, MANAGER, MESSAGES_READ, PREVIEW, REFUSED,
  ROSTER, ROSTER_READ, RUN, RUN3, RUNS_READ, RUN_READ, SENT, SIMULATED_DRAFT, TRACE_READ, TWINS, act, approved,
  draft, message, nobodyIn, ready, refusal,
  row, sentence, standIn, trace, withDrafts,
} from "../../test/simRuns.js";
import { deferred, fakeServer, signIn } from "../../test/server.js";

const button = (name) => screen.getByRole("button", { name });
const noButton = (name) => expect(screen.queryByRole("button", { name })).toBeNull();
const buttons = () => screen.getAllByRole("button").map((b) => b.textContent).filter((t) => t !== "Back to the runs");
const frame = () => screen.getByRole("article");
const DOWN = { status: 500, body: { detail: "The database is down." } };
const TICK = "I confirm this phishing simulation is authorised for these people.";
const tick = () => screen.getByRole("checkbox", { name: TICK });
const alerts = () => screen.getAllByRole("alert").map((a) => a.textContent).filter(Boolean);
const next = () => screen.getByText(/^Next: /).textContent;
afterEach(() => vi.restoreAllMocks());

function opened(run, routes = {}, props = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [RUN_READ(run.id)]: { body: run }, ...nobodyIn(run), ...routes });
  const view = render(<RunView tenantId="t1" id={run.id} made={run} context={CONTEXT} onBack={() => {}} {...props} />);
  return { server, user: userEvent.setup(), ...view };
}
const main3 = (more) => draft({ id: "d-main", tier: 3, ...more });
const second = (more) => draft({ id: "d-two", kind: "tier2_fallback", ...more,
  preview: { ...PREVIEW, full_name: "Cy Tran" } });
const run3 = (...drafts) => ({ ...RUN3, drafts });

describe("what each state allows", () => {
  test.each([
    ["a new run", RUN, ["Draft with Claude"], "Next: draft its email."],
    ["a draft waiting", ready(), ["Draft again with Claude", "Approve this draft"],
      "Next: read the draft below, then approve it."],
    ["approved", approved(), ["Draft again with Claude", "Send to 3 people"],
      "Next: tick that the run is authorised, then send it."],
    ["running", SENT, ["Complete", "Halt"], null],
    ["halted", HALTED, [], null],
    ["completed", COMPLETED, [], null],
  ])("%s", (_, run, names, words) => {
    opened(run);
    expect(screen.queryAllByRole("button").map((b) => b.textContent)).toEqual(["Back to the runs", ...names]);
    if (words) expect(next()).toBe(words);
    else expect(screen.queryByText(/^Next: /)).toBeNull();
    expect(screen.queryAllByRole("checkbox", { name: TICK })).toHaveLength(names.includes("Send to 3 people") ? 1 : 0);
  });

  test.each([
    ["a new run", RUN, []], ["a draft waiting", ready(), ["Drafted"]],
    ["approved", approved(), ["Drafted", "Approved"]], ["running", SENT, ["Drafted", "Approved", "Sent", "Running"]],
    ["halted", HALTED, ["Drafted", "Approved", "Sent", "Running", "Halted"]],
    ["completed", COMPLETED, ["Drafted", "Approved", "Sent", "Running", "Completed"]],
  ])("%s: its steps done", (_, run, done) => {
    opened(run);
    const steps = within(screen.getByRole("list", { name: "The run's steps" })).getAllByRole("listitem");
    expect(steps).toHaveLength(5);
    expect(steps.filter((s) => s.classList.contains("reached")).map((s) => s.textContent)).toEqual(
      done.map((d) => `${d}, done`));
  });

  test("who did what, and when; its people; what is simulated", () => {
    opened(HALTED);
    expect(screen.getByText(`Made by op@example.test, ${localDateTime(RUN.created_at)}.`)).toBeInTheDocument();
    expect(screen.getByText(`Sent by op@example.test, ${localDateTime(SENT.sent_at)}.`)).toBeInTheDocument();
    expect(screen.getByText(`Halted by boss@example.test, ${localDateTime(HALTED.halted_at)}.`)).toBeInTheDocument();
    expect(screen.getByText(/Its emails go to the demo inbox on this PC - none is sent by email/)).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(
      RUN.people.map((p) => p.full_name));
  });

  // a run is watched while it runs (truth-4): its head is short, and what is watched comes to the top of the window - once
  test("running: its head is short - its steps and facts folded under \"About this run\"; not so before or after", () => {
    opened(SENT);
    const about = screen.getByText("About this run").closest("details");
    expect(about.open).toBe(false);
    for (const text of [/^Made by/, /^Sent by/, /^Tier 2 - role-based/, /^A run is a small phishing exercise/]) {
      expect(about).toContainElement(screen.getByText(text));
    }
    expect(about.querySelector("ol.ladder")).not.toBeNull();
    expect(about).not.toContainElement(screen.getByText(/^It is running/));
    expect(about).not.toContainElement(button("Halt"));
    for (const run of [RUN, approved(), HALTED, COMPLETED]) {
      cleanup();
      opened(run);
      expect(screen.queryByText("About this run")).toBeNull();
      expect(screen.getByText(/^Made by/)).toBeInTheDocument();
    }
  });

  describe("the inbox and the trace come to the top of the window", () => {
    const asked = [];
    const tops = [];                                                        // what was brought there, each time
    beforeEach(() => {
      asked.length = 0;
      tops.length = 0;
      Element.prototype.scrollIntoView = function scroll() {
        tops.push(this);
        asked.push([this.className, this.style.scrollMarginTop]);
      };
    });
    afterEach(() => { delete Element.prototype.scrollIntoView; });

    test("when a running run is opened, under the console's bar - and never again by itself", async () => {
      const bar = document.createElement("div");
      bar.className = "topbar";
      bar.style.position = "sticky";
      Object.defineProperty(bar, "offsetHeight", { value: 103 });
      document.body.append(bar);
      const { server, user } = opened(SENT, { [act("halt")]: refusal(409, "ENDED_ALREADY") });
      expect(asked).toEqual([["sim-live", "111px"]]);
      await waitFor(() => expect(server.sent(MESSAGES_READ())).toHaveLength(1));
      vi.spyOn(window, "confirm").mockReturnValue(true);
      await user.click(button("Halt"));                               // refused: the run is read again
      expect(await screen.findByText(sentence("ENDED_ALREADY"))).toBeInTheDocument();
      expect(asked).toHaveLength(1);
      bar.remove();
    });

    test("after the send; a bar that scrolls away leaves no room for itself", async () => {
      const { user } = opened(approved(), { [act("send")]: { body: SENT } });
      expect(asked).toEqual([]);
      await user.click(tick());
      await user.click(button("Send to 3 people"));
      expect(await screen.findByRole("button", { name: "Halt" })).toBeInTheDocument();
      expect(asked).toEqual([["sim-live", "8px"]]);
    });

    test.each([["halted", HALTED], ["completed", COMPLETED]])("not for a %s run: it is read from its head", (_, run) => {
      opened(run);
      expect(asked).toEqual([]);
    });

    // the fourteenth check's ST-2: a press refused as the run runs already - its button is gone, so its line is said in the
    // run's head, which the inbox at the top of the window would hide under the console's bar
    const waiting = withDrafts(draft());
    test.each([
      ["the send", approved(), "send", refusal(409, "SENT_ALREADY"), "Send to 3 people", sentence("SENT_ALREADY")],
      ["the send, its answer not to be read", approved(), "send", { body: null }, "Send to 3 people", SEND_UNREAD],
      ["the approval", waiting, "approve", refusal(409, "APPROVES_BEFORE_SEND", { status: "running" }), "Approve this draft",
        sentence("APPROVES_BEFORE_SEND", { status: "running" })],
      ["the draft", waiting, "draft", refusal(409, "DRAFTS_BEFORE_SEND", { status: "running" }), "Draft again with Claude",
        sentence("DRAFTS_BEFORE_SEND", { status: "running" })],
    ])("%s refused as the run runs already: its head comes to the top instead, with what is said - once", async (_, run,
      what, answer, name, words) => {
      const { server, user } = opened(run, { [act(what)]: answer, [act("halt")]: refusal(409, "ENDED_ALREADY"),
        [RUN_READ()]: { body: SENT } });
      if (what === "send") await user.click(tick());
      await user.click(button(name));
      expect(await screen.findByRole("button", { name: "Halt" })).toBeInTheDocument();
      const head = screen.getByText(words).closest(".panel");
      expect(within(head).getByRole("heading", { level: 2 })).toHaveTextContent(RUN.name);
      expect(tops).toEqual([head]);
      await waitFor(() => expect(server.sent(MESSAGES_READ())).toHaveLength(1));
      vi.spyOn(window, "confirm").mockReturnValue(true);
      await user.click(button("Halt"));                               // the line goes: nothing moves
      expect(await screen.findByText(sentence("ENDED_ALREADY"))).toBeInTheDocument();
      expect(tops).toHaveLength(1);
    });

    test("a refusal whose place is gone while the run is still a draft: the head too; one beside its button: nothing moves",
      async () => {
        const { user } = opened(approved(), { [act("send")]: [refusal(409, "NOT_TICKED_TO_SEND"), DOWN],
          [RUN_READ()]: [{ body: approved() }, { body: withDrafts(draft(APPROVAL), draft({ id: "d9" })) }] });
        await user.click(tick());
        await user.click(button("Send to 3 people"));
        expect(within(tick().closest(".panel")).getByText(sentence("NOT_TICKED_TO_SEND"))).toBeInTheDocument();
        await waitFor(() => expect(button("Send to 3 people")).not.toHaveAttribute("aria-disabled"));
        expect(tops).toEqual([]);
        await user.click(button("Send to 3 people"));
        expect(await screen.findByRole("button", { name: "Approve this draft" })).toBeInTheDocument();
        expect(tops).toEqual([screen.getByText(DOWN.body.detail).closest(".panel")]);
      });
  });

  // everyone removed from the roster before the send (truth-5): the server refuses a draft and a send alike
  test.each([["not drafted", RUN], ["drafted", withDrafts(draft({ preview: null }))],
    ["approved", withDrafts(draft({ ...APPROVAL, preview: null }))]])(
    "a run nobody is left in, %s: it says that it cannot go on, and offers nothing", (_, run) => {
      opened({ ...run, people: [] });
      expect(screen.getByText(/Nobody is left in this run/)).toBeInTheDocument();
      expect(screen.getByText("Everyone this run was made for has been removed from the roster, so it cannot be drafted "
        + "or sent. Make a new run.")).toBeInTheDocument();
      expect(screen.queryByText(/^Next: /)).toBeNull();
      expect(buttons()).toEqual([]);
      expect(screen.queryByRole("heading", { name: "Draft the email" })).toBeNull();
      expect(screen.queryByRole("heading", { name: "Send it to the demo inbox" })).toBeNull();
    });

  test("everyone gone while the send is pressed: its refusal is said in the run's head", async () => {
    const { user } = opened(approved(), { [act("send")]: refusal(409, "NOBODY_TO_SEND"),
      [RUN_READ()]: { body: { ...withDrafts(draft({ ...APPROVAL, preview: null })), people: [] } } });
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    expect(await screen.findByText(/^Everyone this run was made for/)).toBeInTheDocument();
    expect(alerts()).toEqual([sentence("NOBODY_TO_SEND")]);
  });
});

test("from the form to the end: made, drafted, approved, sent, halted - each step's own request, once", async () => {
  signIn(MANAGER);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const server = fakeServer({ [CONTEXT_READ]: { body: CONTEXT }, [RUNS_READ]: [{ body: [] }, { body: [row(HALTED)] }],
    [ROSTER_READ]: { body: ROSTER }, [CREATE]: { status: 201, body: RUN }, [act("draft")]: { body: ready() },
    [act("approve")]: { body: approved() }, [act("send")]: { body: SENT }, [act("halt")]: { body: HALTED },
    ...nobodyIn(SENT) });
  render(<Simulations tenantId="t1" />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "+ New run" }));
  await user.type(screen.getByRole("textbox", { name: "Name" }), "Payroll check");
  await user.selectOptions(await screen.findByRole("combobox", { name: "Department" }), "Finance");
  await user.click(button("Make the run"));
  await user.click(await screen.findByRole("button", { name: "Draft with Claude" }));
  await user.click(await screen.findByRole("button", { name: "Approve this draft" }));
  await user.click(await screen.findByRole("checkbox", { name: TICK }));
  await user.click(button("Send to 3 people"));
  await user.click(await screen.findByRole("button", { name: "Halt" }));
  expect(await screen.findByText(/^Halted by/)).toBeInTheDocument();
  await user.click(button("Back to the runs"));
  expect(await screen.findByRole("row", { name: /Payroll check.*halted/ })).toBeInTheDocument();
  expect(server.sent(act("draft")).map((r) => r.json())).toEqual([{ use: "claude", events: ["ev1", "ev2"] }]);
  expect(server.sent(act("approve")).map((r) => r.json())).toEqual([{ draft: "d1" }]);
  expect(server.sent(act("send")).map((r) => r.json())).toEqual([{ authorized: true, drafts: ["d1"] }]);
  expect(server.sent(act("halt"))).toHaveLength(1);
  expect(server.sent(RUN_READ())).toHaveLength(0);                 // each answer is the run
});

describe("the events a draft may use", () => {
  const events = Array.from({ length: 12 }, (_, i) => ({ id: `e${i}`, title: `Event ${i}`, event_date: null }));

  test("the newest ten are ticked; never more than ten; those ticked are sent", async () => {
    const { server, user } = opened(RUN, { [act("draft")]: { body: ready() } }, { context: { ...CONTEXT, events } });
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes.map((b) => b.checked)).toEqual([...Array(10).fill(true), false, false]);
    expect(boxes.map((b) => b.disabled)).toEqual([...Array(10).fill(false), true, true]);
    await user.click(boxes[0]);
    await user.click(boxes[11]);
    await user.click(button("Draft with Claude"));
    await waitFor(() => expect(server.sent(act("draft"))).toHaveLength(1));
    expect(server.sent(act("draft"))[0].json().events).toEqual(["e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8", "e9",
      "e11"]);
  });

  test("none ticked: none are used - said as an empty list, never left out", async () => {
    const { server, user } = opened(RUN, { [act("draft")]: { body: ready() } });
    for (const box of screen.getAllByRole("checkbox")) await user.click(box);
    await user.click(button("Draft with Claude"));
    await waitFor(() => expect(server.sent(act("draft"))).toHaveLength(1));
    expect(server.sent(act("draft"))[0].json()).toEqual({ use: "claude", events: [] });
  });

  test("each with its day as Claude is told it - its UTC day", () => {
    opened(RUN, {}, { context: { ...CONTEXT, events: [{ id: "x", title: "Late", event_date: "2027-01-04T23:59:00Z" },
      { id: "y", title: "Undated", event_date: null }] } });
    const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" })
      .format(new Date("2027-01-04T12:00:00Z"));
    expect(screen.getByRole("checkbox", { name: `Late ${day}` })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Undated no date" })).toBeChecked();
  });

  test("a context read after the run is opened: its events come ticked; never read: none are named", async () => {
    const { server, user, rerender } = opened(RUN, { [act("draft")]: { body: RUN } }, { context: null });
    await user.click(button("Draft with Claude"));
    await waitFor(() => expect(button("Draft with Claude")).not.toHaveAttribute("aria-disabled"));
    rerender(<RunView tenantId="t1" id="r1" made={RUN} context={CONTEXT} onBack={() => {}} />);
    expect(screen.getAllByRole("checkbox").map((b) => b.checked)).toEqual([true, true]);
    await user.click(button("Draft with Claude"));
    await waitFor(() => expect(server.sent(act("draft"))).toHaveLength(2));
    expect(server.sent(act("draft")).map((r) => r.json())).toEqual([{ use: "claude" },
      { use: "claude", events: ["ev1", "ev2"] }]);
  });
});

describe("the draft", () => {
  test("Drafting... while Claude writes, asked once; then as one person will receive it", async () => {
    const held = deferred();
    const { server, user } = opened(RUN, { [act("draft")]: () => held.promise });
    await user.click(button("Draft with Claude"));
    expect(await screen.findByText(/Claude is writing the email - it can take up to about two minutes/))
      .toBeInTheDocument();
    await user.click(button("Drafting..."));
    held.resolve({ body: ready() });
    const mail = within(await screen.findByRole("article"));
    expect(server.sent(act("draft"))).toHaveLength(1);
    expect(screen.getByText("As Ana Lima will receive it:")).toBeInTheDocument();
    for (const text of ["Hello Ana,", DRAFT.subject, ...DRAFT.paragraphs, DRAFT.button_label,
      `<${PREVIEW.sender_address}>`]) expect(mail.getByText(text)).toBeInTheDocument();
    expect(mail.getByText(DRAFT.sign_off, { selector: "p" })).toBeInTheDocument();
    expect(mail.queryByText(/Simulated/)).toBeNull();
    expect(screen.getByText(`Written by Claude Sonnet 5.5, ${localDateTime("2026-12-22T06:05:00Z")} (5.2 s, an `
      + "estimated $0.0071).")).toBeInTheDocument();
    expect(screen.getByText(/^Its red flags: An urgent deadline; A generic greeting\. They are for the debrief/))
      .toBeInTheDocument();
    expect(screen.queryByText(/Claude is writing/)).toBeNull();
    noButton("Use the simulated draft");
  });

  test("a tag, a script and a reference in a draft are shown as text - no element is made", () => {
    const bad = "<b>bold</b><script>window.hit = 1</script>&lt;i&gt;<img src=x onerror=alert(1)>";
    const content = { subject: `S ${bad}`, sender_role: "x", greeting: "x", paragraphs: [], button_label: "x",
                      sign_off: "x", red_flags: [`F ${bad}`] };
    const preview = { full_name: "Ana Lima", sender_name: `N ${bad}`, sender_address: `A ${bad}`, subject: `S ${bad}`,
      body: { greeting: `G ${bad}`, paragraphs: [`P ${bad}`], button_label: `B ${bad}`, sign_off: `O ${bad}` } };
    const { container } = opened(withDrafts(draft({ content, preview })));
    for (const start of ["S", "G", "P", "B", "O"]) expect(screen.getByText(`${start} ${bad}`)).toBeInTheDocument();
    expect(frame()).toHaveTextContent(`N ${bad}`);
    expect(screen.getByText(/^Its red flags: F <b>/)).toBeInTheDocument();
    expect(container.querySelectorAll("b, script, i, img, iframe")).toHaveLength(0);
    expect(window.hit).toBeUndefined();
  });

  test("a sent run's simulated draft is still labelled so on its card", () => {
    opened({ ...SENT, drafts: [{ ...SIMULATED_DRAFT, ...APPROVAL, preview: null }] });
    expect(frame()).toHaveTextContent("Simulated - not written by Claude");
  });

  test("the fallback's draft names both models; a sent run's is as it was written, read only", () => {
    opened({ ...SENT, drafts: [draft({ ...APPROVAL, preview: null, rescued: true, model_asked: "claude-opus-5-5",
      model_served: "claude-opus-4-8" })] });
    expect(screen.getByText(/^Claude Opus 5.5 declined, and Claude Opus 4.8 wrote it/)).toBeInTheDocument();
    expect(screen.getByText(/each person's own message, with their name, is in the demo inbox/)).toBeInTheDocument();
    expect(within(frame()).getByText(DRAFT.greeting)).toBeInTheDocument();
    expect(within(frame()).getByText(DRAFT.sender_role, { selector: "dd" })).toBeInTheDocument();
    expect(screen.getByText(`Approved by boss@example.test, ${localDateTime(APPROVAL.approved_at)}.`))
      .toBeInTheDocument();
  });

  test("Claude declined: why, and the simulated draft offered - used only when asked, and labelled", async () => {
    const { server, user } = opened(RUN, { [act("draft")]: [{ body: withDrafts(REFUSED) },
      { body: withDrafts(REFUSED, SIMULATED_DRAFT) }] });
    await user.click(button("Draft with Claude"));
    expect(await screen.findByText("Claude declined to write this draft (its category: cyber).")).toBeInTheDocument();
    expect(screen.queryByRole("article")).toBeNull();
    expect(server.sent(act("draft"))).toHaveLength(1);
    expect(screen.queryByRole("combobox")).toBeNull();                       // nothing kept
    await user.click(button("Use the simulated draft"));
    expect(await screen.findByRole("article")).toHaveTextContent("Simulated - not written by Claude");
    expect(server.sent(act("draft"))[1].json()).toEqual({ use: "simulated" });
    expect(screen.getByText("Written by the simulated provider - nothing was sent to Claude.")).toBeInTheDocument();
    expect(screen.queryByText(/Claude declined/)).toBeNull();
    noButton("Use the simulated draft");
  });

  test("a call that failed: errors.py's sentence; a draft written before it still stands", () => {
    opened(withDrafts(draft(APPROVAL), FAILED));
    expect(screen.getByText(`${FAILURES.network} The draft below still stands.`)).toBeInTheDocument();
    expect(frame()).toBeInTheDocument();
    expect(button("Send to 3 people")).toBeInTheDocument();
  });

  test("the request refused: the server's sentence, the run read again, the drafts offered", async () => {
    const { status, sentence: words } = capsRefusals().drafts_cap;
    const { server, user } = opened(RUN, { [act("draft")]: [{ status, body: { detail: words } },
      { body: withDrafts(SIMULATED_DRAFT) }], [RUN_READ()]: { body: { ...RUN, kept: KEPT.slice(0, 1) } } });
    noButton("Use the simulated draft");
    await user.click(button("Draft with Claude"));
    expect(await screen.findByText(words)).toBeInTheDocument();
    expect(server.sent(RUN_READ())).toHaveLength(1);
    expect(await screen.findByRole("button", { name: "Use this kept draft" })).toBeInTheDocument();
    await user.click(button("Use the simulated draft"));
    expect(await screen.findByRole("article")).toBeInTheDocument();
    expect(alerts()).toEqual([]);
    noButton("Use this kept draft");
  });

  // decision 15: they are offered only while Claude's draft is not ready (the thirteenth check's SM-2)
  test.each([["being written by an earlier request", { status: 409, body: { detail: "A draft is being written." } },
    { body: { ...RUN, kept: KEPT, drafting_since: new Date().toISOString() } }, "Read it again"],
  ["lost on its way", DOWN, DOWN, "Try again"]])(
    "Claude's draft, %s, there when the run is read again: nothing is offered in its place any more, and the refusal is "
      + "gone", async (_, answer, reread, press) => {
      const { user } = opened(RUN, { [act("draft")]: answer,
        [RUN_READ()]: [reread, { body: { ...ready(), kept: KEPT } }] });
      await user.click(button("Draft with Claude"));
      expect(await screen.findByRole("button", { name: "Use the simulated draft" })).toBeInTheDocument();
      expect(alerts()).toEqual([answer.body.detail]);
      await user.click(await screen.findByRole("button", { name: press }));
      expect(await screen.findByRole("article")).toBeInTheDocument();
      noButton("Use the simulated draft");
      noButton("Use this kept draft");
      expect(alerts()).toEqual([]);
    });

  // Claude's request refused (a cap, no key), then the simulated one fails once (SM-3): it is there to be tried again
  test.each([["the simulated draft", "Use the simulated draft"], ["the kept one", "Use this kept draft"]])(
    "using %s fails: said, and both stay offered", async (_, name) => {
      const { status, sentence: words } = capsRefusals().drafts_cap;
      const { user } = opened({ ...RUN, kept: KEPT }, { [act("draft")]: [{ status, body: { detail: words } }, DOWN,
        { body: withDrafts(SIMULATED_DRAFT) }], [RUN_READ()]: { body: { ...RUN, kept: KEPT } } });
      await user.click(button("Draft with Claude"));
      await user.click(await screen.findByRole("button", { name }));
      await waitFor(() => expect(alerts()).toEqual([DOWN.body.detail]));
      expect(button("Use the simulated draft")).toBeInTheDocument();
      expect(button("Use this kept draft")).toBeInTheDocument();
      await user.click(button("Use the simulated draft"));
      expect(await screen.findByRole("article")).toHaveTextContent("Simulated - not written by Claude");
      noButton("Use the simulated draft");
    });

  // ... and when what is offered rests on Claude's stored attempt (the fourteenth check's ST-6)
  test.each([["the simulated draft", "Use the simulated draft", RUN, withDrafts(REFUSED, SIMULATED_DRAFT)],
    ["the kept one, of a run whose other email is still missing", "Use this kept draft", RUN3,
      { ...RUN3, drafts: [REFUSED, draft({ kept_from_at: "2026-12-20T14:00:00Z" })] }]])(
    "%s written, its answer lost on the way: the failure's line goes when the run read again has it",
    async (_, name, run, has) => {
      const { user } = opened({ ...run, drafts: [REFUSED], kept: KEPT }, { [act("draft", run.id)]: DOWN,
        [RUN_READ(run.id)]: [DOWN, { body: { ...has, kept: KEPT } }] });
      await user.click(button(name));
      await waitFor(() => expect(alerts()).toEqual([DOWN.body.detail]));                // not read again yet: said
      await user.click(await screen.findByRole("button", { name: "Try again" }));
      expect(await screen.findByRole("article")).toBeInTheDocument();
      expect(alerts()).toEqual([]);
    });

  test("a kept draft: chosen by its approval, copied by its id, said to be a copy", async () => {
    const kept = [{ id: "k9", kind: "main", approved_at: "2026-12-21T15:00:00Z" }, KEPT[0]];
    const copy = draft({ id: "d-copy", kept_from_at: "2026-12-20T14:00:00Z", elapsed_ms: null, cost_micro_usd: 0 });
    const { server, user } = opened({ ...withDrafts(REFUSED), kept }, { [act("draft")]: { body: withDrafts(copy) } });
    const choice = screen.getByRole("combobox", { name: "or one approved for an earlier run" });
    expect(within(choice).getAllByRole("option").map((o) => o.textContent)).toEqual(kept.map((k) =>
      localDateTime(k.approved_at)));
    await user.selectOptions(choice, "k1");
    await user.click(button("Use this kept draft"));
    expect(await screen.findByRole("article")).toHaveTextContent(`Kept from ${localDate("2026-12-20T14:00:00Z")}`);
    expect(server.sent(act("draft"))[0].json()).toEqual({ use: "kept", draft: "k1" });
    expect(screen.getByText(/^Copied from an approved draft of an earlier run, written by Claude Sonnet 5.5/))
      .toBeInTheDocument();
    expect(button("Approve this draft")).toBeInTheDocument();                 // it needs its own approval
  });

  test("an answer that cannot be read: said as asked for, never as a failure, and the run read again", async () => {
    const { user } = opened(RUN, { [act("draft")]: { body: { id: "r1" } }, [RUN_READ()]: { body: ready() } });
    await user.click(button("Draft with Claude"));
    expect(await screen.findByRole("article")).toBeInTheDocument();
    expect(screen.getByText(DRAFT_UNREAD)).toBeInTheDocument();
    expect(alerts()).toEqual([]);
    noButton("Use the simulated draft");
  });

  test("when another request may be writing one: between the server's own two bounds (caps.STALE, caps.AHEAD)", () => {
    const minutes = (name) => Number(new RegExp(`\\n${name} = timedelta\\(minutes=(\\d+)\\)`)
      .exec(backend("ai", "caps.py"))[1]);
    expect([STALE_MS, AHEAD_MS]).toEqual([minutes("STALE") * 60_000, minutes("AHEAD") * 60_000]);
    expect(backend("ai", "caps.py")).toContain("since is not None and now - STALE <= since <= now + AHEAD\n");
    const started = (ago) => isDrafting({ drafting_since: new Date(Date.now() - ago).toISOString() });
    const second = 1000;
    expect([STALE_MS + second, STALE_MS - 5 * second, 0, 5 * second - AHEAD_MS, -second - AHEAD_MS, -86_400_000]
      .map(started)).toEqual([false, true, true, true, false, false]);
    expect([null, undefined].map((since) => isDrafting({ drafting_since: since }))).toEqual([false, false]);
  });

  test("another request writes one now: said, with a read again - an old, stuck one is not, nor one of a clock put back", async () => {
    const now = { ...RUN, drafting_since: new Date(Date.now() - 60_000).toISOString() };
    const { user, unmount } = opened(now, { [RUN_READ()]: { body: ready() } });
    expect(screen.getByText(/A draft is being written for this run since/)).toBeInTheDocument();
    await user.click(button("Read it again"));
    expect(await screen.findByRole("article")).toBeInTheDocument();
    unmount();
    for (const ago of [6, -2, -1440]) {           // minutes: stuck; the PC's clock was put back since it was taken
      const { unmount: gone } = opened({ ...RUN, drafting_since: new Date(Date.now() - ago * 60_000).toISOString() });
      expect(screen.queryByText(/A draft is being written/)).toBeNull();
      gone();
    }
  });
});

describe("the approval", () => {
  test("refused as a newer draft was written: the server's sentence, and the newer one shown", async () => {
    const newer = draft({ id: "d2", preview: { ...PREVIEW, subject: "The newer one" } });
    const { server, user } = opened(ready(), { [act("approve")]: refusal(409, "NOT_THE_NEWEST"),
      [RUN_READ()]: { body: withDrafts(draft(), newer) } });
    await user.click(button("Approve this draft"));
    expect(await screen.findByText(sentence("NOT_THE_NEWEST"))).toBeInTheDocument();
    expect(await screen.findByText("The newer one")).toBeInTheDocument();
    expect(server.sent(act("approve"))).toHaveLength(1);
  });

  test("an answer that cannot be read: read again, never called a failure", async () => {
    const { user } = opened(ready(), { [act("approve")]: { body: {} }, [RUN_READ()]: { body: approved() } });
    await user.click(button("Approve this draft"));
    expect(await screen.findByRole("button", { name: "Send to 3 people" })).toBeInTheDocument();
    expect(screen.getByText(APPROVE_UNREAD)).toBeInTheDocument();
    expect(alerts()).toEqual([]);
  });

  test("a draft nobody is sent now cannot be approved, and holds nothing up", () => {
    opened({ ...RUN3, people: RUN3.people.slice(0, 2), drafts: [main3(APPROVAL),
      { ...second(), preview: null }] });
    expect(screen.getByText("Nobody in this run is sent this draft now.")).toBeInTheDocument();
    noButton("Approve this draft");
    expect(button("Send to 2 people")).toBeInTheDocument();
  });

  test("a read that answers late never puts back what the approval changed", async () => {
    const held = deferred();
    const run = { ...ready(), drafting_since: new Date().toISOString() };
    const { user } = opened(run, { [RUN_READ()]: () => held.promise, [act("approve")]: { body: approved() } });
    await user.click(button("Read it again"));
    await user.click(button("Approve this draft"));
    await screen.findByRole("button", { name: "Send to 3 people" });
    held.resolve({ body: ready() });
    await new Promise((resolve) => { setTimeout(resolve, 20); });
    noButton("Approve this draft");
  });
});

describe("the send", () => {
  test("needs the tick: nothing is sent without it; taken back, it is needed again", async () => {
    const { server, user } = opened(approved(), { [act("send")]: { body: SENT } });
    expect(tick()).not.toBeChecked();
    expect(tick().closest(".panel")).toHaveTextContent("in the demo inbox on this PC. Nothing is sent by email.");
    expect(button("Send to 3 people")).toBeDisabled();
    await user.click(button("Send to 3 people"));
    await user.click(tick());
    expect(button("Send to 3 people")).toBeEnabled();
    await user.click(tick());
    expect(button("Send to 3 people")).toBeDisabled();
    expect(server.sent(act("send"))).toHaveLength(0);
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    expect(await screen.findByRole("button", { name: "Halt" })).toBeInTheDocument();
    expect(server.sent(act("send")).map((r) => r.json())).toEqual([{ authorized: true, drafts: ["d1"] }]);
    expect(screen.queryByRole("checkbox", { name: TICK })).toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: RUN.name })).toHaveFocus();
  });

  test("a new draft waits for its own approval - and the tick is given anew after it", async () => {
    const { user } = opened(approved(), { [act("draft")]: { body: withDrafts(draft(APPROVAL), draft({ id: "d2" })) },
      [act("approve")]: { body: withDrafts(draft(APPROVAL), draft({ id: "d2", ...APPROVAL })) } });
    await user.click(tick());
    await user.click(button("Draft again with Claude"));
    await user.click(await screen.findByRole("button", { name: "Approve this draft" }));
    expect(await screen.findByRole("checkbox", { name: TICK })).not.toBeChecked();
  });

  test("refused: the server's sentence beside it; sent once while it is on its way", async () => {
    const held = deferred();
    const { server, user } = opened(approved(), { [act("send")]: () => held.promise });
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    await user.click(await screen.findByRole("button", { name: "Sending..." }));
    const words = { names: "Ben Okoro" };
    held.resolve(refusal(422, "LEFT_TO_SEND", words));
    expect(await screen.findByText(sentence("LEFT_TO_SEND", words))).toBeInTheDocument();
    expect(server.sent(act("send"))).toHaveLength(1);
    expect(server.sent(RUN_READ())).toHaveLength(1);
  });

  test("sent in another tab meanwhile: said in the run's head, and shown running", async () => {
    const { user } = opened(approved(), { [act("send")]: refusal(409, "SENT_ALREADY"), [RUN_READ()]: { body: SENT } });
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    expect(await screen.findByRole("button", { name: "Halt" })).toBeInTheDocument();
    expect(alerts()).toEqual([sentence("SENT_ALREADY")]);
  });

  // F-b: a send takes the newest approved draft of each kind - with two managers at once, maybe one this page never
  // showed; the send names what it shows, and the server refuses when it would take others
  test("names the approved drafts the page shows - one of each kind somebody is sent, the newest, never another",
    async () => {
      const two = [main3({ id: "old", ...APPROVAL }), main3(APPROVAL), second(APPROVAL)];
      const { server, user, unmount } = opened(run3(...two), { [act("send", "r3")]: refusal(409, "SENT_ALREADY") });
      await user.click(tick());
      await user.click(button("Send to 3 people"));
      await waitFor(() => expect(server.sent(act("send", "r3"))).toHaveLength(1));
      expect(server.sent(act("send", "r3"))[0].json()).toEqual({ authorized: true, drafts: ["d-main", "d-two"] });
      unmount();
    });

  // until the send a person's `effective_tier` is the create's; a draft's `preview` says who is sent it NOW (N3463) - and
  // the send goes by now
  test("a manager came on file since the run was made: the Tier 2 draft has no preview, and is not named", async () => {
    const { server, user } = opened(run3(main3(APPROVAL), { ...second(APPROVAL), preview: null }),
      { [act("send", "r3")]: refusal(409, "SENT_ALREADY") });
    expect(RUN3.people[2].effective_tier).toBe(2);
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    await waitFor(() => expect(server.sent(act("send", "r3"))).toHaveLength(1));
    expect(server.sent(act("send", "r3"))[0].json()).toEqual({ authorized: true, drafts: ["d-main"] });
  });

  test("the drafts a send names (run.js): each kind's newest somebody is sent now, once it is approved", () => {
    const all3 = { ...RUN3, people: RUN3.people.map((p) => ({ ...p, effective_tier: 3 })) };
    // a manager taken off since: the Tier 2 draft has a preview, though every person's tier is still the create's
    expect(shownDrafts({ ...all3, drafts: [main3(APPROVAL), second(APPROVAL)] })).toEqual(["d-main", "d-two"]);
    expect(shownDrafts(run3(main3(APPROVAL), second()))).toEqual(["d-main"]);                      // not approved
    expect(shownDrafts(run3(main3(APPROVAL), main3({ id: "newer" })))).toEqual([]);                // a newer one waits
    expect(shownDrafts(run3(main3(APPROVAL), main3({ ...FAILED, id: "f", kind: "main" })))).toEqual(["d-main"]);
    expect(shownDrafts(RUN)).toEqual([]);
  });

  // sim_runs.NOT_THE_DRAFTS_SHOWN (F-b)
  const NOT_SHOWN = "What would be sent is not what this page showed: another draft was approved since, someone is sent "
    + "another draft now, or someone was removed from the run. Read the run again, then send what it shows. Nothing was "
    + "sent.";
  test("another draft was approved since: the server's sentence stays beside the send, the run read again shows that "
    + "draft, and the tick is given anew for it", async () => {
    const theirs = draft({ id: "d9", ...APPROVAL, preview: { ...PREVIEW, subject: "Somebody else's" } });
    const { server, user } = opened(approved(), {
      [act("send")]: [{ status: 409, body: { detail: NOT_SHOWN } }, { body: SENT }],
      [RUN_READ()]: { body: withDrafts(draft(APPROVAL), theirs) } });
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    expect(await screen.findByText("Somebody else's")).toBeInTheDocument();
    expect(within(tick().closest(".panel")).getByText(NOT_SHOWN)).toBeInTheDocument();
    expect(tick()).not.toBeChecked();
    await user.click(tick());
    expect(screen.getByText(NOT_SHOWN)).toBeInTheDocument();
    await user.click(button("Send to 3 people"));
    expect(await screen.findByRole("button", { name: "Halt" })).toBeInTheDocument();
    expect(server.sent(act("send")).map((r) => r.json().drafts)).toEqual([["d1"], ["d9"]]);
    expect(alerts()).toEqual([]);
  });

  test("... and when the draft read again waits for its approval, the sentence is said in the run's head", async () => {
    const { user } = opened(approved(), { [act("send")]: { status: 409, body: { detail: NOT_SHOWN } },
      [RUN_READ()]: { body: withDrafts(draft(APPROVAL), draft({ id: "d9" })) } });
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    expect(await screen.findByRole("button", { name: "Approve this draft" })).toBeInTheDocument();
    expect(alerts()).toEqual([NOT_SHOWN]);
  });

  test("an answer that cannot be read: said, read again", async () => {
    const { user } = opened(approved(), { [act("send")]: { body: null }, [RUN_READ()]: { body: SENT } });
    await user.click(tick());
    await user.click(button("Send to 3 people"));
    expect(await screen.findByRole("button", { name: "Halt" })).toBeInTheDocument();
    expect(screen.getByText(SEND_UNREAD)).toBeInTheDocument();
    expect(alerts()).toEqual([]);
  });
});

describe("Halt and Complete", () => {
  test.each([["Halt", "halt", HALTED, /^Halt this run\?/, /^Halted by/],
    ["Complete", "complete", COMPLETED, /^Complete this run\?/, /^Completed by/]])(
    "%s asks first, then ends it - no button is left", async (name, path, after, ask, line) => {
      const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
      const { server, user } = opened(SENT, { [act(path)]: { body: after } });
      await user.click(button(name));
      expect(confirm.mock.calls[0][0]).toMatch(ask);
      expect(confirm.mock.calls[0][0]).toMatch(/can never run again/);
      expect(server.sent(act(path))).toHaveLength(0);
      confirm.mockReturnValue(true);
      await user.click(button(name));
      expect(await screen.findByText(line)).toBeInTheDocument();
      expect(buttons()).toEqual([]);
      expect(server.sent(act(path))).toHaveLength(1);
    });

  // an Open that fails while Halt is on its way asked the run again, and took the Halt's answer's place (SM-5)
  test.each([["refused", DOWN, () => expect(alerts()).toContain(DOWN.body.detail)],
    ["done", { body: HALTED }, () => expect(screen.getByText(/^Halted by/)).toBeInTheDocument()]])(
    "%s with an Open failing meanwhile: its answer is what counts, and the run is not read over it",
    async (_, answer, shown) => {
      vi.spyOn(window, "confirm").mockReturnValue(true);
      const [open, end] = [deferred(), deferred()];
      const run = { ...SENT, people: RUN.people.slice(0, 1) };
      const { server, user } = opened(run, { [MESSAGES_READ()]: { body: [message(RUN.people[0])] },
        [TRACE_READ()]: { body: trace(run) }, [standIn("open", RUN.people[0])]: () => open.promise,
        [act("halt")]: () => end.promise, [RUN_READ()]: { body: run } });
      await user.click(await screen.findByRole("button", { name: "Open" }));
      await user.click(button("Halt"));
      open.resolve({ status: 500, body: { detail: "The database is locked." } });
      expect(await screen.findByText("The database is locked.")).toBeInTheDocument();
      expect(server.sent(RUN_READ())).toHaveLength(0);
      end.resolve(answer);
      await waitFor(shown);
    });

  test("refused: the server's sentence, and the run as it is now", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { user } = opened(SENT, { [act("halt")]: refusal(409, "ENDED_ALREADY"), [RUN_READ()]: { body: COMPLETED } });
    await user.click(button("Halt"));
    expect(await screen.findByText(/^Completed by/)).toBeInTheDocument();
    expect(alerts()).toEqual([sentence("ENDED_ALREADY")]);
  });

  test("... and a change that then goes through clears it: the run is as that change answered it", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { user } = opened(SENT, { [act("halt")]: refusal(409, "ENDED_ALREADY"), [RUN_READ()]: DOWN,
      [act("complete")]: { body: COMPLETED } });
    await user.click(button("Halt"));
    expect(await screen.findByText(/The run could not be read again/)).toBeInTheDocument();
    await user.click(button("Complete"));
    expect(await screen.findByText(/^Completed by/)).toBeInTheDocument();
    expect(screen.queryByText(/The run could not be read again/)).toBeNull();
  });

  test("the read again failing too: said, with a way to try again", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { user } = opened(SENT, { [act("halt")]: refusal(409, "ENDED_ALREADY"),
      [RUN_READ()]: [{ status: 500, body: { detail: "The database is down." } }, { body: COMPLETED }] });
    await user.click(button("Halt"));
    expect(await screen.findByText(/The run could not be read again: The database is down\./)).toBeInTheDocument();
    await user.click(button("Try again"));
    expect(await screen.findByText(/^Completed by/)).toBeInTheDocument();
    expect(screen.queryByText(/could not be read again/)).toBeNull();
  });
});

describe("a Tier 3 run with someone who has no manager on file: two drafts (decision 4 (1))", () => {
  test("both are asked for at once, said so; each says whose it is and is approved by itself", async () => {
    const held = deferred();
    const { server, user } = opened(RUN3, { [act("draft", "r3")]: () => held.promise,
      [act("approve", "r3")]: { body: run3(main3(APPROVAL), second()) } });
    const people = screen.getByRole("table");
    expect(within(people).getByRole("row", { name: /Ana Lima/ })).toHaveTextContent("Tier 3 - from their manager");
    expect(within(people).getByRole("row", { name: /Cy Tran/ })).toHaveTextContent("Tier 2 - no manager on file");
    await user.click(button("Draft with Claude"));
    expect(await screen.findByText(/Claude is writing two emails - each can take up to about two minutes/))
      .toBeInTheDocument();
    held.resolve({ body: run3(main3(), second()) });
    expect(await screen.findByText("For Ana Lima, Ben Okoro. As Ana Lima will receive it:")).toBeInTheDocument();
    expect(screen.getByText("For Cy Tran. As Cy Tran will receive it:")).toBeInTheDocument();
    expect(server.sent(act("draft", "r3"))[0].json()).toEqual({ use: "claude", events: ["ev1", "ev2"] });
    const [first] = screen.getAllByRole("button", { name: "Approve this draft" });
    await user.click(first);
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Approve this draft" })).toHaveLength(1));
    expect(server.sent(act("approve", "r3"))[0].json()).toEqual({ draft: "d-main" });
    expect(screen.getByText("Approved.")).toBeInTheDocument();
    noButton("Send to 3 people");                                  // the other still waits
  });

  test("one written again alone, with the events ticked", async () => {
    const both = run3(main3(), second());
    const { server, user } = opened(both, { [act("draft", "r3")]: { body: both } });
    await user.click(screen.getByRole("checkbox", { name: /Canteen refit/ }));
    await user.click(screen.getAllByRole("button", { name: "Write this one again with Claude" })[1]);
    await waitFor(() => expect(server.sent(act("draft", "r3"))).toHaveLength(1));
    expect(server.sent(act("draft", "r3"))[0].json()).toEqual({ use: "claude", events: ["ev1"],
      kind: "tier2_fallback" });
  });

  test("one written again from its own card and refused: said on that card, where it was pressed (SM-6)", async () => {
    const { status, sentence: words } = capsRefusals().drafts_cap;
    const both = run3(main3(), second());
    const { user } = opened(both, { [act("draft", "r3")]: { status, body: { detail: words } },
      [RUN_READ("r3")]: { body: both } });
    await user.click(screen.getAllByRole("button", { name: "Write this one again with Claude" })[1]);
    const said = await screen.findByText(words);
    expect(within(said.closest(".panel")).getByRole("heading", { level: 2 })).toHaveTextContent("The Tier 2 draft");
    expect(button("Use the simulated draft")).toBeInTheDocument();         // offered in the draft's panel, for that kind
  });

  test("the second refused after the first was written: the missing one is asked for, and offered, alone", async () => {
    const why = capsRefusals().drafts_cap;
    const words = sentence("SECOND_NOT_WRITTEN", { why: why.sentence });
    const { server, user } = opened(RUN3, { [RUN_READ("r3")]: { body: { ...run3(main3()), kept: KEPT } },
      [act("draft", "r3")]: [{ status: why.status, body: { detail: words } }, { body: run3(main3(), second()) }] });
    await user.click(button("Draft with Claude"));
    expect(await screen.findByText(words)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Draft the missing email with Claude" })).toBeInTheDocument();
    expect(within(screen.getByRole("combobox")).getAllByRole("option").map((o) => o.textContent)).toEqual(
      [`Tier 2, ${localDateTime(KEPT[1].approved_at)}`]);
    await user.click(button("Use the simulated draft"));
    await waitFor(() => expect(server.sent(act("draft", "r3"))).toHaveLength(2));
    expect(server.sent(act("draft", "r3"))[1].json()).toEqual({ use: "simulated", kind: "tier2_fallback" });
  });

  test("the missing one is asked of Claude alone: the draft written is not written again", async () => {
    const { server, user } = opened(run3(main3(APPROVAL)),
      { [act("draft", "r3")]: { body: run3(main3(APPROVAL), second()) } });
    await user.click(button("Draft the missing email with Claude"));
    expect(await screen.findByRole("button", { name: "Approve this draft" })).toBeInTheDocument();
    expect(server.sent(act("draft", "r3")).map((r) => r.json())).toEqual([{ use: "claude", events: ["ev1", "ev2"],
      kind: "tier2_fallback" }]);
  });

  test("its own draft failed: the second was never asked for, so both are offered at once", async () => {
    const { server, user } = opened({ ...run3(main3({ ...FAILED, id: "f", kind: "main", tier: 3 })), kept: KEPT },
      { [act("draft", "r3")]: { body: run3(main3(), second()) } });
    expect(screen.getByText(`The draft from their manager: ${FAILURES.network}`)).toBeInTheDocument();
    expect(within(screen.getByRole("combobox")).getAllByRole("option")).toHaveLength(2);
    await user.click(button("Use the simulated draft"));
    await waitFor(() => expect(server.sent(act("draft", "r3"))).toHaveLength(1));
    expect(server.sent(act("draft", "r3"))[0].json()).toEqual({ use: "simulated" });
  });

  // the fourteenth check's ST-1: a draft for one kind takes nothing from the other, which still has none
  describe("one kind's draft used, the other still without one: what is offered for it stays", () => {
    const why = capsRefusals().drafts_cap;
    const NO = { status: why.status, body: { detail: why.sentence } };
    const failedMain = main3({ ...FAILED, id: "f", kind: "main", tier: 3 });
    const copy = main3({ id: "d-copy", kept_from_at: "2026-12-20T14:00:00Z" });
    const options = () => within(screen.getByRole("combobox")).getAllByRole("option").map((o) => o.textContent);
    const asked = (server) => server.sent(act("draft", "r3")).map((r) => r.json());
    const TIER2_KEPT = [`Tier 2, ${localDateTime(KEPT[1].approved_at)}`];

    test("after Claude's request was refused: the kept one for their manager's email, then the simulated Tier 2 one",
      async () => {
        const { server, user } = opened({ ...RUN3, kept: KEPT }, { [act("draft", "r3")]: [NO,
          { body: { ...run3(copy), kept: KEPT } }, { body: { ...run3(copy, second({ provider: "simulated" })), kept: KEPT } }],
        [RUN_READ("r3")]: { body: { ...RUN3, kept: KEPT } } });
        await user.click(button("Draft with Claude"));
        expect(await screen.findByText(why.sentence)).toBeInTheDocument();
        expect(options()).toHaveLength(2);
        await user.click(button("Use this kept draft"));
        expect(await screen.findByRole("article")).toBeInTheDocument();
        expect(alerts()).toEqual([]);                                 // the refusal's line went with the draft that came
        expect(options()).toEqual(TIER2_KEPT);
        await user.click(button("Use the simulated draft"));
        await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(2));
        expect(asked(server).slice(1)).toEqual([{ use: "kept", draft: "k1" }, { use: "simulated", kind: "tier2_fallback" }]);
        noButton("Use the simulated draft");
        noButton("Use this kept draft");
      });

    test("... and when the kept one then fails, both emails' stay offered", async () => {
      const { user } = opened({ ...RUN3, kept: KEPT }, { [act("draft", "r3")]: [NO, DOWN],
        [RUN_READ("r3")]: { body: { ...RUN3, kept: KEPT } } });
      await user.click(button("Draft with Claude"));
      await user.click(await screen.findByRole("button", { name: "Use this kept draft" }));
      await waitFor(() => expect(alerts()).toEqual([DOWN.body.detail]));
      expect(options()).toHaveLength(2);
    });

    test("after Claude's draft failed: the same - and the approval of the one used takes nothing either", async () => {
      const { user } = opened({ ...run3(failedMain), kept: KEPT }, {
        [act("draft", "r3")]: { body: { ...run3(failedMain, copy), kept: KEPT } },
        [act("approve", "r3")]: { body: { ...run3(failedMain, { ...copy, ...APPROVAL }), kept: KEPT } } });
      await user.click(button("Use this kept draft"));
      await user.click(await screen.findByRole("button", { name: "Approve this draft" }));
      expect(await screen.findByText("Approved.")).toBeInTheDocument();
      expect(next()).toBe("Next: draft the email still missing - for Cy Tran.");
      expect(button("Use the simulated draft")).toBeInTheDocument();
      expect(options()).toEqual(TIER2_KEPT);
    });

    test("not once Claude has written one since: the missing one is asked of Claude first", () => {
      opened({ ...run3(failedMain, main3()), kept: KEPT });
      expect(button("Draft the missing email with Claude")).toBeInTheDocument();
      noButton("Use the simulated draft");
      noButton("Use this kept draft");
    });

    test("the missing one asked of Claude and refused: said, and what is offered is still its own", async () => {
      const { user } = opened({ ...run3(failedMain, copy), kept: KEPT }, { [act("draft", "r3")]: NO,
        [RUN_READ("r3")]: { body: { ...run3(failedMain, copy), kept: KEPT } } });
      await user.click(button("Draft the missing email with Claude"));
      await waitFor(() => expect(alerts()).toEqual([why.sentence]));
      expect(options()).toEqual(TIER2_KEPT);
    });
  });

  test("one approved, the other not written: who it is for is named, and the send says the server's refusal",
    async () => {
      const words = { who: "Cy Tran (the Tier 2 draft, for people with no manager on file)" };
      const { server, user } = opened(run3(main3(APPROVAL)),
        { [act("send", "r3")]: refusal(409, "NOT_APPROVED", words) });
      expect(next()).toBe("Next: draft the email still missing - for Cy Tran.");
      expect(screen.getByText("No approved draft yet for Cy Tran: draft it above first.")).toBeInTheDocument();
      await user.click(tick());
      await user.click(button("Send to 3 people"));
      expect(await screen.findByText(sentence("NOT_APPROVED", words))).toBeInTheDocument();
      expect(server.sent(act("send", "r3"))).toHaveLength(1);
    });
});

test("two people of one name are told apart before the send too: whose draft, whose email, who still lacks one", () => {
  const [, one, two] = TWINS;
  const run = { ...RUN3, people: [{ ...one, effective_tier: 3 }, { ...two, effective_tier: 2 }] };
  opened({ ...run, drafts: [main3({ preview: { ...PREVIEW, full_name: "Dana Khalil" } })] });
  expect(screen.getByText("For Dana Khalil (1). As Dana Khalil (1) will receive it:")).toBeInTheDocument();
  cleanup();
  opened({ ...run, drafts: [main3({ ...APPROVAL, preview: { ...PREVIEW, full_name: "Dana Khalil" } })] });
  expect(next()).toBe("Next: draft the email still missing - for Dana Khalil (2).");
});

describe("where a run stands (run.js)", () => {
  test("a kind's newest draft is of those with content; an attempt after it that came to none is said apart", () => {
    const [part, ...rest] = progress(withDrafts(draft({ id: "a" }), draft({ id: "b" }), REFUSED)).kinds;
    expect(rest).toEqual([]);
    expect([part.written.id, part.failed.id]).toEqual(["b", "d-refused"]);
    expect(progress(withDrafts(REFUSED, draft({ id: "a" }))).kinds[0].failed).toBeNull();
  });

  test("what a refused request to draft stands for: the kinds with no newer draft than when it was asked", () => {
    const kinds = (main, two) => progress(run3(main3({ id: main }), ...(two ? [second({ id: two })] : []))).kinds;
    const both = { kind: undefined, over: newest(kinds("a", "b")) };
    expect(standing(null, kinds("a", "b"))).toBeNull();
    expect(standing(both, kinds("a", "b"))).toEqual({ kind: undefined });                      // every kind, as asked
    expect(standing(both, kinds("newer", "b"))).toEqual({ kind: "tier2_fallback" });           // that one alone now
    expect(standing(both, kinds("newer", "newer too"))).toBeNull();
    const one = { kind: "tier2_fallback", over: newest(kinds("a")) };
    expect(standing(one, kinds("newer"))).toEqual({ kind: "tier2_fallback" });
    expect(standing(one, kinds("a", "b"))).toBeNull();
  });

  test("whether Claude's last attempt came to none: of Claude's own attempts alone, whichever kind each was for", () => {
    const main = main3({ ...FAILED, id: "f", kind: "main" });
    const copy = main3({ id: "c", kept_from_at: "2026-12-20T14:00:00Z" });
    expect(cameToNone(RUN3)).toBe(false);                                                 // never asked
    expect(cameToNone(run3(main))).toBe(true);
    expect(cameToNone(run3(main, copy, { ...second(), provider: "simulated" }))).toBe(true);
    expect(cameToNone(run3(main, main3()))).toBe(false);
    expect(cameToNone(run3(main3(), { ...REFUSED, id: "r", kind: "tier2_fallback" }))).toBe(true);
    expect(cameToNone(run3(main3(), { ...FAILED, provider: "simulated" }))).toBe(false);
  });

  test("the kind a simulated or a kept draft is offered for", () => {
    const kind = (name, written, failed) => ({ kind: name, written, failed });
    expect(offeredKind([kind("main", null, {}), kind("tier2_fallback", null, null)])).toBeUndefined();
    expect(offeredKind([kind("main", {}, null), kind("tier2_fallback", null, {})])).toBe("tier2_fallback");
    expect(offeredKind([kind("main", {}, {}), kind("tier2_fallback", {}, null)])).toBe("main");
    expect(offeredKind([kind("main", {}, {}), kind("tier2_fallback", {}, {})])).toBeUndefined();
    expect(offeredKind([kind("main", {}, null)], "tier2_fallback")).toBe("tier2_fallback");
  });
});
