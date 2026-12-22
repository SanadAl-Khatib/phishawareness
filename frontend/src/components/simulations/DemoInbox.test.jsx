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
  message, nobodyIn, refusal, sentence, standIn,
} from "../../test/simRuns.js";
import { deferred, fakeServer, signIn } from "../../test/server.js";

const [ANA, BEN] = PEOPLE;
const OPENED = "2026-12-22T06:16:10Z";
const REPORTED = "2026-12-22T06:17:02Z";
const opened = (p, more) => message(p, { opened_at: OPENED, ...more });

function drawn(run = SENT, routes = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [RUN_READ(run.id)]: { body: run }, ...nobodyIn(run), [MESSAGES_READ()]: { body: MESSAGES },
    ...routes });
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
