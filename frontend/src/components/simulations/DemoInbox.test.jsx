// Phase 9c, R10-b (R10 (b) - PLAN_PHASE9C_BUILD.md section 7; decision 22; SR-05, SR-14): the demo inbox of a sent run -
// one person's email at a time, as an email: who it is from, its subject, whom it is to, its words and its one button.
// It is closed until it is opened for the person; Open and "Report phishing" stand in for the person and say so, and
// each is recorded once. Every field is text; the button opens the message's own traced link apart, with no referrer;
// one link of another shape and no email is shown. An ended run's emails are read, and nothing more is offered. Only
// fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import RunView from "./RunView.jsx";
import { OPEN_UNREAD, REPORT_UNREAD } from "../../simApi.js";
import { localClock, localDate, localDateTime } from "../../time.js";
import { DRAFT } from "../../test/aiProvider.js";
import {
  COMPLETED, CONTEXT, HALTED, MANAGER, MESSAGES, MESSAGES_READ, PEOPLE, PREVIEW, RUN, RUN_READ, SENT, approved, linkOf,
  TRACE_READ, TWINS, message, nobodyIn, refusal, sentence, standIn, trace, traced,
} from "../../test/simRuns.js";
import { deferred, fakeServer, signIn } from "../../test/server.js";

const [ANA, BEN, CY] = PEOPLE;
const OPENED = "2026-12-22T06:16:10Z";
const REPORTED = "2026-12-22T06:17:02Z";
const opened = (p, more) => message(p, { opened_at: OPENED, ...more });

function drawn(run = SENT, routes = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [RUN_READ(run.id)]: { body: run }, ...nobodyIn(run), [MESSAGES_READ()]: { body: MESSAGES },
    [TRACE_READ()]: { body: trace(run, PEOPLE.map((p) => traced(p))) }, ...routes });
  render(<RunView tenantId="t1" id={run.id} made={run} context={CONTEXT} onBack={() => {}} />);
  return { server, user: userEvent.setup() };
}
const panel = () => screen.getByRole("heading", { name: "Demo inbox" }).closest(".panel");
const inbox = () => within(panel());
const mail = async () => within(await inbox().findByRole("article"));
const button = (name) => inbox().getByRole("button", { name });
const noButton = (name) => expect(inbox().queryByRole("button", { name })).toBeNull();
const alerts = () => inbox().queryAllByRole("alert").map((a) => a.textContent).filter(Boolean);
const pick = (user, name) => user.click(within(inbox().getByRole("group", { name: "Whose inbox" }))
  .getByRole("button", { name }));

describe("one person's email", () => {
  test("a demo inbox, said so; closed until it is opened: who it is from, its subject, whom it is to and when",
    async () => {
      drawn();
      const m = await mail();
      expect(panel()).toHaveTextContent("on this PC - nothing was sent by email");
      expect(m.getByRole("heading", { name: PREVIEW.subject })).toBeInTheDocument();
      expect(m.getByText(PREVIEW.sender_name)).toBeInTheDocument();
      expect(m.getByText(`<${PREVIEW.sender_address}>`)).toBeInTheDocument();
      expect(m.getByText("to Ana Lima")).toBeInTheDocument();
      expect(m.getByText(localDateTime(SENT.sent_at))).toBeInTheDocument();
      expect(m.getByText("Not opened yet - press Open to open it as Ana Lima would.")).toBeInTheDocument();
      expect(m.queryByText("Hello Ana,")).toBeNull();
      expect(m.queryByRole("link")).toBeNull();
      expect(panel()).toHaveTextContent("You stand in for Ana Lima");
      expect(panel()).toHaveTextContent("Open and Report phishing are recorded as theirs");
    });

  test("Open stands in for the person: recorded once, and the email is read - its button their own link, opened apart",
    async () => {
      const { server, user } = drawn(SENT, { [standIn("open", ANA)]: { body: opened(ANA) } });
      await mail();
      await user.click(button("Open"));
      const m = await mail();
      expect(await m.findByText("Hello Ana,")).toBeInTheDocument();
      for (const text of DRAFT.paragraphs) expect(m.getByText(text)).toBeInTheDocument();
      expect(m.getByText(DRAFT.sign_off, { selector: "p" })).toBeInTheDocument();
      const links = m.getAllByRole("link");
      expect(links).toHaveLength(1);
      expect(links[0]).toHaveTextContent(DRAFT.button_label);
      expect(links[0]).toHaveAttribute("href", linkOf(ANA));
      expect(links[0]).toHaveAttribute("target", "_blank");
      expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
      expect(m.queryByText(/^Not opened yet/)).toBeNull();
      expect(inbox().getByText(`opened ${localClock(OPENED)}`)).toBeInTheDocument();
      noButton("Open");
      expect(button("Report phishing")).toBeInTheDocument();
      expect(server.sent(standIn("open", ANA)).map((r) => r.json())).toEqual([{}]);
    });

  test("reported without being opened: recorded, said, and still closed; opened after it", async () => {
    const { server, user } = drawn(SENT, {
      [standIn("report", ANA)]: { body: message(ANA, { reported_at: REPORTED }) },
      [standIn("open", ANA)]: { body: opened(ANA, { reported_at: REPORTED }) } });
    await mail();
    await user.click(button("Report phishing"));
    expect(await inbox().findByText(`reported ${localClock(REPORTED)}`)).toBeInTheDocument();
    noButton("Report phishing");
    expect((await mail()).getByText(/^Not opened yet/)).toBeInTheDocument();
    await user.click(button("Open"));
    expect(await (await mail()).findByText("Hello Ana,")).toBeInTheDocument();
    noButton("Open");
    expect(server.sent(standIn("report", ANA))).toHaveLength(1);
    expect(alerts()).toEqual([]);
  });

  // a run sent on 31 December and shown on 1 January (truth-6): the trace names the day, and so does the inbox
  test("opened and reported on another day than it was sent: each says its day, as the trace does", async () => {
    const [then, later] = ["2027-01-01T06:05:12Z", "2027-01-01T06:06:00Z"];
    drawn(SENT, { [MESSAGES_READ()]: { body: [message(ANA, { opened_at: then, reported_at: later })] } });
    expect(await inbox().findByText(`opened ${localDate(then)}, ${localClock(then)}`)).toBeInTheDocument();
    expect(inbox().getByText(`reported ${localDate(later)}, ${localClock(later)}`)).toBeInTheDocument();
  });

  test("another person: their own email, their own link, their own Open", async () => {
    const { server, user } = drawn(SENT, { [MESSAGES_READ()]: { body: [opened(ANA), ...MESSAGES.slice(1)] },
      [standIn("open", BEN)]: { body: opened(BEN) } });
    expect(await (await mail()).findByText("Hello Ana,")).toBeInTheDocument();
    const names = within(inbox().getByRole("group", { name: "Whose inbox" })).getAllByRole("button");
    expect(names.map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual(
      [["Ana Lima", "true"], ["Ben Okoro", "false"], ["Cy Tran", "false"]]);
    await pick(user, "Ben Okoro");
    expect((await mail()).getByText("to Ben Okoro")).toBeInTheDocument();
    expect(panel()).toHaveTextContent("You stand in for Ben Okoro");
    await user.click(button("Open"));
    expect(await (await mail()).findByRole("link")).toHaveAttribute("href", linkOf(BEN));
    expect(server.requests.filter((r) => r.method === "POST").map((r) => r.path)).toEqual(
      [standIn("open", BEN).slice("POST ".length)]);
  });

  test("a tag, a script and a reference in any field are shown as text - no element is made", async () => {
    const bad = (n) => `${n} <b>bold</b><script>window.hit = 1</script>&lt;i&gt;<img src=x onerror=alert(1)>`;
    drawn(SENT, { [MESSAGES_READ()]: { body: [opened(ANA, { full_name: bad("W"), sender_name: bad("N"),
      sender_address: bad("A"), subject: bad("S"), body: { greeting: bad("G"), paragraphs: [bad("P1"), bad("P2")],
        button_label: bad("B"), sign_off: bad("O") } })] } });
    const m = await mail();
    for (const n of ["S", "N", "G", "P1", "P2", "B", "O"]) expect(m.getByText(bad(n))).toBeInTheDocument();
    expect(m.getByText(`<${bad("A")}>`)).toBeInTheDocument();
    expect(m.getByText(`to ${bad("W")}`)).toBeInTheDocument();
    expect(panel().querySelectorAll("b, script, i, img, iframe")).toHaveLength(0);
    expect(window.hit).toBeUndefined();
  });

  test("the simulated draft's email is labelled, and a kept one says when it was kept from - closed too", async () => {
    const { user } = drawn(SENT, { [MESSAGES_READ()]: { body: [message(ANA, { simulated: true }),
      message(BEN, { kept_from_at: "2026-12-20T14:00:00Z" })] } });
    expect((await mail()).getByText("Simulated - not written by Claude")).toBeInTheDocument();
    await pick(user, "Ben Okoro");
    expect((await mail()).getByText(`Kept from ${localDate("2026-12-20T14:00:00Z")}`)).toBeInTheDocument();
    expect((await mail()).queryByText(/Simulated/)).toBeNull();
  });

  test("a message with no link (N3214): its button is words alone, and that is said", async () => {
    drawn(SENT, { [MESSAGES_READ()]: { body: [opened(ANA, { link: null })] } });
    const m = await mail();
    expect(m.getByText(DRAFT.button_label)).toBeInTheDocument();
    expect(m.queryByRole("link")).toBeNull();
    expect(inbox().getByText(/This email has no link/)).toBeInTheDocument();
  });
});

describe("what a run's state allows", () => {
  test.each([["halted", HALTED], ["completed", COMPLETED]])("%s: each email is read, opened or not, and nothing is "
    + "offered - its link still leads to our page", async (_, run) => {
    drawn(run);
    const m = await mail();
    expect(m.getByText("Hello Ana,")).toBeInTheDocument();
    expect(m.getByRole("link")).toHaveAttribute("href", linkOf(ANA));
    expect(m.queryByText(/^Not opened yet/)).toBeNull();
    noButton("Open");
    noButton("Report phishing");
    expect(panel()).toHaveTextContent("This run has ended: nothing more is recorded.");
    expect(panel()).not.toHaveTextContent("You stand in for");
  });

  test("a run not sent yet has no inbox, and none is asked for", () => {
    const { server } = drawn(approved());
    expect(screen.queryByRole("heading", { name: "Demo inbox" })).toBeNull();
    expect(server.sent(MESSAGES_READ())).toHaveLength(0);
    drawn(RUN);
    expect(screen.queryByRole("heading", { name: "Demo inbox" })).toBeNull();
  });

  test("everyone removed from the roster since: said", async () => {
    drawn(SENT, { [MESSAGES_READ()]: { body: [] } });
    expect(await inbox().findByText(/No emails are left/)).toBeInTheDocument();
    expect(inbox().queryByRole("article")).toBeNull();
  });
});

describe("Open and Report: refused, unread, one at a time", () => {
  test("the run ended meanwhile: the server's sentence, the run and the inbox read again", async () => {
    const { server, user } = drawn(SENT, { [standIn("open", ANA)]: refusal(409, "ENDED_SO_NOT_RECORDED"),
      [RUN_READ()]: { body: HALTED } });
    await mail();
    await user.click(button("Open"));
    expect(await screen.findByText(/^Halted by/)).toBeInTheDocument();
    expect(alerts()).toEqual([sentence("ENDED_SO_NOT_RECORDED")]);
    expect((await mail()).getByText("Hello Ana,")).toBeInTheDocument();
    noButton("Open");
    expect(server.sent(MESSAGES_READ())).toHaveLength(2);
  });

  test.each([["Open", "open", OPEN_UNREAD, { opened_at: OPENED }, `opened ${localClock(OPENED)}`],
    ["Report phishing", "report", REPORT_UNREAD, { reported_at: REPORTED }, `reported ${localClock(REPORTED)}`]])(
    "%s, its answer unread: said as asked for, never as a failure - the inbox, read again, shows it",
    async (name, what, words, change, shown) => {
      const { user } = drawn(SENT, { [standIn(what, ANA)]: { body: {} },
        [MESSAGES_READ()]: [{ body: MESSAGES }, { body: [message(ANA, change), ...MESSAGES.slice(1)] }] });
      await mail();
      await user.click(button(name));
      expect(await inbox().findByText(shown)).toBeInTheDocument();
      expect(inbox().getByText(words)).toBeInTheDocument();
      expect(alerts()).toEqual([]);
    });

  test("one at a time: a second press while it is on its way sends nothing; its words belong to the person", async () => {
    const held = deferred();
    const { server, user } = drawn(SENT, { [standIn("open", ANA)]: () => held.promise });
    await mail();
    await user.click(button("Open"));
    await user.click(await inbox().findByRole("button", { name: "Opening..." }));
    await user.click(button("Report phishing"));
    await pick(user, "Ben Okoro");
    await user.click(button("Open"));
    held.resolve(refusal(409, "RECORDS_WHEN_RUNNING", { status: "halted" }));
    await waitFor(() => expect(server.sent(MESSAGES_READ())).toHaveLength(2));
    expect(server.requests.filter((r) => r.method === "POST")).toHaveLength(1);
    expect(alerts()).toEqual([]);                                            // Ana's, not Ben's
    await pick(user, "Ana Lima");
    expect(alerts()).toEqual([sentence("RECORDS_WHEN_RUNNING", { status: "halted" })]);
  });

  test("a read of the inbox that answers late never closes what an Open opened", async () => {
    const held = deferred();
    let reads = 0;
    const late = () => { reads += 1; return reads === 2 ? held.promise : { body: MESSAGES }; };
    const { server, user } = drawn(SENT, { [MESSAGES_READ()]: late, [standIn("open", ANA)]: { body: opened(ANA) },
      [standIn("report", ANA)]: refusal(409, "ENDED_SO_NOT_RECORDED") });
    await mail();
    await user.click(button("Report phishing"));
    await waitFor(() => expect(server.sent(MESSAGES_READ())).toHaveLength(2));
    await user.click(button("Open"));
    expect(await (await mail()).findByText("Hello Ana,")).toBeInTheDocument();
    held.resolve({ body: MESSAGES });
    await new Promise((resolve) => { setTimeout(resolve, 20); });
    expect((await mail()).getByText("Hello Ana,")).toBeInTheDocument();
  });
});

// someone is removed from the roster while the run runs, in another tab (the thirteenth check's model-2): the trace hears
// it first; an Open pressed for them is refused, and must never be pressed for someone else
describe("a person removed from the run meanwhile", () => {
  const LEFT = MESSAGES.filter((m) => m.employee_id !== BEN.employee_id);
  const all3 = trace(SENT, PEOPLE.map((p) => traced(p)));
  const pills = () => within(inbox().getByRole("group", { name: "Whose inbox" })).getAllByRole("button");
  const posts = (server) => server.requests.filter((r) => r.method === "POST").map((r) => r.path.split("/").slice(-2));

  test("Open refused as they are gone: said at the inbox's top with their name, nobody chosen - and a person is picked "
    + "before anything is pressed again", async () => {
    const { server, user } = drawn(SENT, { [TRACE_READ()]: { body: all3 }, [standIn("open", BEN)]: refusal(404,
      "MESSAGE_NOT_FOUND"), [MESSAGES_READ()]: [{ body: MESSAGES }, { body: LEFT }] });
    await mail();
    await pick(user, "Ben Okoro");
    await user.click(button("Open"));
    await waitFor(() => expect(alerts()).toEqual(["Nothing was recorded for Ben Okoro: message not found."]));
    await waitFor(() => expect(pills().map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual(
      [["Ana Lima", "false"], ["Cy Tran", "false"]]));
    expect(inbox().getByText("Ben Okoro is no longer in this run. Choose whose email to read.")).toBeInTheDocument();
    expect(inbox().queryByRole("article")).toBeNull();
    noButton("Open");
    noButton("Report phishing");
    await pick(user, "Cy Tran");
    expect((await mail()).getByText("to Cy Tran")).toBeInTheDocument();
    expect(posts(server)).toEqual([["m-e2", "open"]]);
    expect(alerts()).toEqual(["Nothing was recorded for Ben Okoro: message not found."]);
  });

  test("the first by name, whom nobody picked, is gone too: the next one does not take their place", async () => {
    drawn(SENT, { [MESSAGES_READ()]: [{ body: MESSAGES }, { body: MESSAGES.slice(1) }],
      [TRACE_READ()]: { body: trace(SENT, PEOPLE.slice(1).map((p) => traced(p))) } });
    expect(await inbox().findByText("Ana Lima is no longer in this run. Choose whose email to read."))
      .toBeInTheDocument();
    expect(inbox().queryByRole("article")).toBeNull();
  });

  test("the trace no longer has them: the inbox is read again - once -, so nothing is offered for them", async () => {
    const { server, user } = drawn(SENT, { [TRACE_READ()]: { body: trace(SENT, [traced(ANA), traced(CY)]) },
      [MESSAGES_READ()]: [{ body: MESSAGES }, { body: LEFT }] });
    await waitFor(() => expect(pills()).toHaveLength(2));
    expect(server.sent(MESSAGES_READ())).toHaveLength(2);
    expect((await mail()).getByText("to Ana Lima")).toBeInTheDocument();
    expect(alerts()).toEqual([]);
    await pick(user, "Cy Tran");
    expect(server.sent(MESSAGES_READ())).toHaveLength(2);
  });

  test("... and an inbox that still has them is not asked for over and over", async () => {
    const { server } = drawn(SENT, { [TRACE_READ()]: { body: trace(SENT, [traced(ANA), traced(CY)]) } });
    await waitFor(() => expect(server.sent(MESSAGES_READ())).toHaveLength(2));
    await new Promise((resolve) => { setTimeout(resolve, 30); });
    expect(server.sent(MESSAGES_READ())).toHaveLength(2);
  });

  test("... never while an Open is on its way: its refusal is said", async () => {
    const [held, polled] = [deferred(), deferred()];
    const { server, user } = drawn(SENT, { [TRACE_READ()]: () => polled.promise,
      [MESSAGES_READ()]: [{ body: MESSAGES }, { body: LEFT }], [standIn("open", BEN)]: () => held.promise });
    await mail();
    await pick(user, "Ben Okoro");
    await user.click(button("Open"));
    polled.resolve({ body: trace(SENT, [traced(ANA), traced(CY)]) });
    await waitFor(() => expect(screen.getByRole("heading", { name: "Live trace" }).closest(".panel"))
      .toHaveTextContent("Ben Okoro is no longer in this run."));
    expect(server.sent(MESSAGES_READ())).toHaveLength(1);
    held.resolve(refusal(404, "MESSAGE_NOT_FOUND"));
    await waitFor(() => expect(alerts()).toEqual(["Nothing was recorded for Ben Okoro: message not found."]));
  });
});

// the fourteenth check's ST-8: picked, then gone from every list - their name, and who is left to pick
test("a person picked of two, then removed: both the inbox and the trace name them, and the one left is offered in each",
  async () => {
    const run = { ...SENT, people: [ANA, BEN] };
    const polled = deferred();
    const { user } = drawn(run, { [TRACE_READ()]: () => polled.promise,
      [MESSAGES_READ()]: [{ body: MESSAGES.slice(0, 2) }, { body: MESSAGES.slice(0, 1) }] });
    await mail();
    await pick(user, "Ben Okoro");
    polled.resolve({ body: trace(run, [traced(ANA)]) });
    expect(await inbox().findByText("Ben Okoro is no longer in this run. Choose whose email to read.")).toBeInTheDocument();
    const part = (name) => within(screen.getByRole("heading", { name }).closest(".panel"));
    expect(part("Live trace").getByText("Ben Okoro is no longer in this run.")).toBeInTheDocument();
    for (const box of [inbox(), part("Live trace"), part("The calculation")]) {
      expect(box.getByRole("button", { name: /^Ana Lima/ })).toHaveAttribute("aria-pressed", "false");
    }
    await user.click(part("The calculation").getByRole("button", { name: "Ana Lima" }));
    expect((await mail()).getByText("to Ana Lima")).toBeInTheDocument();
  });

// two people of one name in a run (model-1): numbered everywhere on the page, the same number for the same person
describe("two people of one name", () => {
  test("each is told apart: the inbox, the email, the trace, the people - and the one pressed for is the one meant",
    async () => {
      const [, one, two] = TWINS;
      const run = { ...SENT, people: TWINS };
      const { server, user } = drawn(run, { [MESSAGES_READ()]: { body: TWINS.map((p) => message(p)) },
        [TRACE_READ()]: { body: trace(run, TWINS.map((p) => traced(p))) }, [standIn("open", two)]: { body: opened(two) } });
      await mail();
      const names = ["Ana Lima", "Dana Khalil (1)", "Dana Khalil (2)"];
      const texts = (box, q) => [...box.querySelectorAll(q)].map((el) => el.textContent);
      expect(texts(panel(), ".who-pick button")).toEqual(names);
      await waitFor(() => expect(texts(document, ".trace-name")).toEqual(names));
      expect(within(screen.getByRole("heading", { name: "The people" }).closest(".panel")).getAllByRole("rowheader")
        .map((th) => th.textContent)).toEqual(names);
      await pick(user, "Dana Khalil (2)");
      expect((await mail()).getByText("to Dana Khalil (2)")).toBeInTheDocument();
      expect(panel()).toHaveTextContent("You stand in for Dana Khalil (2)");
      expect(screen.getAllByRole("heading", { level: 3, name: "Dana Khalil (2)" })).not.toHaveLength(0);
      await user.click(button("Open"));
      await waitFor(() => expect(server.sent(standIn("open", two))).toHaveLength(1));
      expect(server.sent(standIn("open", one))).toHaveLength(0);
      expect(await (await mail()).findByText("Hello Dana,")).toBeInTheDocument();
    });

  test("numbered by who is meant, not by their place: one gone from the trace, the other keeps the number", async () => {
    const run = { ...SENT, people: TWINS };
    drawn(run, { [MESSAGES_READ()]: { body: TWINS.map((p) => message(p)) },
      [TRACE_READ()]: { body: trace(run, [TWINS[0], TWINS[2]].map((p) => traced(p))) } });
    await waitFor(() => expect([...document.querySelectorAll(".trace-name")].map((el) => el.textContent)).toEqual(
      ["Ana Lima", "Dana Khalil (2)"]));
  });
});

// ... and whoever is gone, for good: numbered among everyone the page has seen in the run (the fourteenth check's ST-4, ST-9)
describe("one of two people of one name removed", () => {
  const run = { ...SENT, people: TWINS };
  const [ana, one, two] = TWINS;
  const names = (selector) => [...document.querySelectorAll(selector)].map((el) => el.textContent);
  const lists = () => ({ inbox: names(".who-pick button"), trace: names(".trace-name"),
    calculation: names(".calc-people .name-btn"),
    people: within(screen.getByRole("heading", { name: "The people" }).closest(".panel")).getAllByRole("rowheader")
      .map((th) => th.textContent) });
  const both = ["Ana Lima", "Dana Khalil (1)", "Dana Khalil (2)"];
  const left = ["Ana Lima", "Dana Khalil (2)"];

  test("gone from the messages and the trace: the other keeps the number in the inbox, the trace and the calculation",
    async () => {
      drawn(run, { [MESSAGES_READ()]: { body: [ana, two].map((p) => message(p)) },
        [TRACE_READ()]: { body: trace(run, [ana, two].map((p) => traced(p))) } });
      await waitFor(() => expect(lists()).toEqual({ inbox: left, trace: left, calculation: left, people: both }));
    });

  test("... and from the run, read again after an Open refused: the other is still (2) everywhere, the one gone (1)",
    async () => {
      const after = { ...run, people: [ana, two] };
      const { user } = drawn(run, { [RUN_READ()]: { body: after }, [standIn("open", one)]: refusal(404, "MESSAGE_NOT_FOUND"),
        [MESSAGES_READ()]: [{ body: TWINS.map((p) => message(p)) }, { body: [ana, two].map((p) => message(p)) }],
        [TRACE_READ()]: [{ body: trace(run, TWINS.map((p) => traced(p))) }, { body: trace(run, [ana, two].map((p) => traced(p))) }] });
      await mail();
      await waitFor(() => expect(lists()).toEqual({ inbox: both, trace: both, calculation: both, people: both }));
      await pick(user, "Dana Khalil (1)");
      await user.click(button("Open"));
      await waitFor(() => expect(lists()).toEqual({ inbox: left, trace: left, calculation: left, people: left }),
        { timeout: 4000 });
      expect(alerts()).toEqual(["Nothing was recorded for Dana Khalil (1): message not found."]);
      expect(inbox().getByText("Dana Khalil (1) is no longer in this run. Choose whose email to read.")).toBeInTheDocument();
    }, 10_000);

  test("the first of them, whom nobody picked: named with the number", async () => {
    const two2 = { ...SENT, people: [one, two] };
    drawn(two2, { [MESSAGES_READ()]: [{ body: [one, two].map((p) => message(p)) }, { body: [message(two)] }],
      [TRACE_READ()]: { body: trace(two2, [traced(two)]) } });
    expect(await inbox().findByText("Dana Khalil (1) is no longer in this run. Choose whose email to read."))
      .toBeInTheDocument();
    expect(names(".who-pick button")).toEqual(["Dana Khalil (2)"]);
  });
});

describe("an inbox that cannot be read", () => {
  test("why, and Try again reads it again", async () => {
    const { user } = drawn(SENT, { [MESSAGES_READ()]: [{ status: 500, body: { detail: "The database is down." } },
      { body: MESSAGES }] });
    expect(await inbox().findByText("Couldn't read the inbox: The database is down.")).toBeInTheDocument();
    expect(inbox().queryByText(/No emails are left/)).toBeNull();
    await user.click(button("Try again"));
    expect((await mail()).getByText("to Ana Lima")).toBeInTheDocument();
    expect(alerts()).toEqual([]);
  });

  test("one link of another shape: no email is shown, and no link is drawn (SR-14)", async () => {
    drawn(SENT, { [MESSAGES_READ()]: { body: [opened(ANA), opened(BEN, { link: "javascript:alert(1)" })] } });
    expect(await inbox().findByText(/Couldn't read the inbox: The server did not answer properly/)).toBeInTheDocument();
    expect(inbox().queryByRole("article")).toBeNull();
    expect(document.querySelectorAll("a[href]")).toHaveLength(0);
  });
});
