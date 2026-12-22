// Phase 9c, R10-a (R10 - PLAN_PHASE9C_BUILD.md section 7; BD-03): the local runs' calls, in simApi.js - R10's own
// module (2.3: api.js is S4's). Each answer is held to the shape the backend gives (backend/app/api/sim_schemas.py -
// ContextOut, RunRowOut, RunOut with DraftRowOut's `rescued` and `preview`, N3462 and N3463): every answer the backend
// gives passes; another shape is a failed read - or, for a change, the change's own "made, its answer unread"
// (UNREAD_CHANGE: the server made it before it answered). Only fetch is replaced.
import { describe, expect, test } from "vitest";
import { UNREAD_CHANGE } from "./api.js";
import {
  APPROVE_UNREAD, COMPLETE_UNREAD, CREATE_UNREAD, DRAFT_UNREAD, HALT_UNREAD, OPEN_UNREAD, REPORT_UNREAD, SEND_UNREAD,
  approveDraft, completeRun, createRun, draftRun, getMessages, getRun, getRunContext, getTrace, haltRun, listRuns,
  openMessage, reportMessage, sendRun,
} from "./simApi.js";
import { DRAFT, backend } from "./test/aiProvider.js";
import {
  COMPLETED, CONTEXT, CONTEXT_READ, CREATE, FAILED, HALTED, KEPT, MANAGER, MESSAGES, MESSAGES_READ, PEOPLE, PREVIEW,
  REFUSED, RUN, RUN3, RUNS_READ, RUN_READ, SENT, SIMULATED_DRAFT, TRACE_READ, act, approved, draft, linkOf, message,
  ready, refusal, row, sentence, standIn, trace, traced, withDrafts,
} from "./test/simRuns.js";
import { fakeServer, signIn } from "./test/server.js";

const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
function signedIn(routes) {
  signIn(MANAGER);
  document.cookie = "pa_csrf=csrf-1; path=/";
  return fakeServer(routes);
}

describe("the form's context (GET .../sim/context, ContextOut)", () => {
  test("every answer the backend gives is read - allowed with a profile and events, and none of them", async () => {
    const none = { ticked: false, profile: null, events: [], per_run_cap: 1 };
    const { per_run_cap: _, ...older } = CONTEXT;                     // a server before F-b: no failed read
    signedIn({ [CONTEXT_READ]: [{ body: CONTEXT }, { body: none }, { body: older }] });
    await expect(getRunContext("t1")).resolves.toEqual(CONTEXT);
    await expect(getRunContext("t1")).resolves.toEqual(none);
    await expect(getRunContext("t1")).resolves.toEqual(older);
  });

  test.each([
    ["not a record", [CONTEXT]], ["ticked not a boolean", { ...CONTEXT, ticked: "yes" }],
    ["the people a run may have a text", { ...CONTEXT, per_run_cap: "10" }],
    ["the people a run may have not whole", { ...CONTEXT, per_run_cap: 2.5 }],
    ...["org_name", "industry", "locale", "sending_domain"].map((k) => [`the profile's ${k} missing`,
      { ...CONTEXT, profile: { ...CONTEXT.profile, [k]: undefined } }]),
    ["the profile not a record", { ...CONTEXT, profile: "Contoso" }], ["no events", { ...CONTEXT, events: null }],
    ["an event without an id", { ...CONTEXT, events: [{ title: "x", event_date: null }] }],
    ["an event without a title", { ...CONTEXT, events: [{ id: "ev1", event_date: null }] }],
    ["an event's date not a time", { ...CONTEXT, events: [{ id: "ev1", title: "x", event_date: "soon" }] }],
  ])("%s: a failed read", async (_, body) => {
    signedIn({ [CONTEXT_READ]: { body } });
    await expect(getRunContext("t1")).rejects.toThrow(NOT_PROPER);
  });
});

describe("the list (GET .../sim/runs, RunRowOut)", () => {
  test("every row the backend gives is read, and none", async () => {
    const rows = [RUN, SENT, HALTED, COMPLETED].map((r) => row(r));
    signedIn({ [RUNS_READ]: [{ body: rows }, { body: [] }] });
    await expect(listRuns("t1")).resolves.toEqual(rows);
    await expect(listRuns("t1")).resolves.toEqual([]);
  });

  test.each([
    ["no id", { id: null }], ["no name", { name: 7 }], ["the tier not whole", { tier: 1.5 }],
    ["no vector", { vector: null }], ["a status the platform has not", { status: "paused" }],
    ["the people a list", { people: [] }], ["no created_at", { created_at: null }],
    ["sent_at not a time", { sent_at: "later" }],
  ])("%s: a failed read", async (_, change) => {
    signedIn({ [RUNS_READ]: { body: [row(RUN), { ...row(RUN), ...change }] } });
    await expect(listRuns("t1")).rejects.toThrow(NOT_PROPER);
  });

  test("the statuses are the platform's (models.CampaignStatus)", async () => {
    const [, enumBody] = /class CampaignStatus\(str, enum\.Enum\):\n((?: {4}\w+ = "\w+"\n)+)/
      .exec(backend("db", "models.py"));
    const statuses = [...enumBody.matchAll(/"(\w+)"/g)].map(([, s]) => s);
    expect(statuses).toHaveLength(5);
    signedIn({ [RUNS_READ]: { body: statuses.map((status) => ({ ...row(RUN), status })) } });
    await expect(listRuns("t1")).resolves.toHaveLength(5);
  });
});

describe("one run (GET .../sim/runs/{id}, RunOut)", () => {
  test.each([
    ["a new run", RUN], ["drafted", ready()], ["approved", approved()], ["sent", SENT], ["halted", HALTED],
    ["completed", COMPLETED],
    ["a refused, a failed and a simulated draft", withDrafts(REFUSED, FAILED, SIMULATED_DRAFT)],
    ["being drafted, with kept drafts on offer", { ...RUN, drafting_since: "2026-12-22T06:04:00Z", kept: KEPT }],
    ["a kept copy, rescued", withDrafts(draft({ kept_from_at: "2026-12-19T15:00:00Z", rescued: true,
                                                elapsed_ms: null }))],
    ["a draft of a kind nobody is sent now", withDrafts(draft({ preview: null }))],
    ["everyone in it removed", { ...RUN, people: [] }],
  ])("%s: read", async (_, run) => {
    signedIn({ [RUN_READ()]: { body: run } });
    await expect(getRun("t1", "r1")).resolves.toEqual(run);
  });

  test("another run's answer: a failed read", async () => {
    signedIn({ [RUN_READ()]: { body: RUN3 } });
    await expect(getRun("t1", "r1")).rejects.toThrow(NOT_PROPER);
  });

  const inDraft = (change) => withDrafts(draft(change));
  const inPreview = (change) => inDraft({ preview: { ...PREVIEW, ...change } });
  test.each([
    ["no name", { ...RUN, name: null }], ["the tier a text", { ...RUN, tier: "2" }],
    ["no vector", { ...RUN, vector: null }], ["a status the platform has not", { ...RUN, status: "paused" }],
    ["the department a number", { ...RUN, department: 4 }],
    ["no people", { ...RUN, people: null }],
    ...["employee_id", "full_name", "department"].map((k) => [`a person's ${k} missing`,
      { ...RUN, people: [{ ...RUN.people[0], [k]: undefined }] }]),
    ["a person's tier not whole", { ...RUN, people: [{ ...RUN.people[0], effective_tier: null }] }],
    ["no created_at", { ...RUN, created_at: null }], ["no created_by", { ...RUN, created_by: null }],
    ...["sent_at", "halted_at", "completed_at", "drafting_since"].map((k) => [`${k} not a time`,
      { ...RUN, [k]: "soon" }]),
    ...["sent_by", "halted_by", "completed_by"].map((k) => [`${k} not a text`, { ...RUN, [k]: 7 }]),
    ["no drafts", { ...RUN, drafts: null }], ["nothing kept, not a list", { ...RUN, kept: null }],
    ["a kept draft without an id", { ...RUN, kept: [{ ...KEPT[0], id: null }] }],
    ["a kept draft of another kind", { ...RUN, kept: [{ ...KEPT[0], kind: "other" }] }],
    ["a kept draft without its approval's time", { ...RUN, kept: [{ ...KEPT[0], approved_at: null }] }],
    ["a draft without an id", inDraft({ id: null })], ["a draft of another kind", inDraft({ kind: "other" })],
    ["a draft's tier not whole", inDraft({ tier: null })], ["another provider", inDraft({ provider: "openai" })],
    ["a draft's status unknown", inDraft({ status: "sent" })], ["model_asked not a text", inDraft({ model_asked: 1 })],
    ["model_served not a text", inDraft({ model_served: 1 })], ["the cost not whole", inDraft({ cost_micro_usd: 0.5 })],
    ["the time not whole", inDraft({ elapsed_ms: 1.5 })], ["stop_reason not a text", inDraft({ stop_reason: 1 })],
    ["the category not a text", inDraft({ refusal_category: 1 })],
    ["error_kind not a text", inDraft({ error_kind: 1 })],
    ["a ready draft with no content", inDraft({ content: null })],
    ["an approved draft with no content", inDraft({ status: "approved", content: null })],
    ...["subject", "sender_role", "greeting", "button_label", "sign_off"].map((k) => [`the content's ${k} missing`,
      inDraft({ content: { ...DRAFT, [k]: null } })]),
    ["the paragraphs not a list", inDraft({ content: { ...DRAFT, paragraphs: "one" } })],
    ["a red flag not a text", inDraft({ content: { ...DRAFT, red_flags: [1] } })],
    ["kept_from_at not a time", inDraft({ kept_from_at: "once" })],
    ["a draft's created_at missing", inDraft({ created_at: null })],
    ["a draft's created_by missing", inDraft({ created_by: null })],
    ["approved_at not a time", inDraft({ approved_at: "now" })],
    ["approved_by not a text", inDraft({ approved_by: 1 })], ["rescued missing", inDraft({ rescued: undefined })],
    ...["full_name", "sender_name", "sender_address", "subject"].map((k) => [`the preview's ${k} missing`,
      inPreview({ [k]: null })]),
    ["the preview without a body", inPreview({ body: null })],
    ...["greeting", "button_label", "sign_off"].map((k) => [`the preview's ${k} missing`,
      inPreview({ body: { ...PREVIEW.body, [k]: null } })]),
    ["the preview's paragraphs not a list", inPreview({ body: { ...PREVIEW.body, paragraphs: null } })],
  ])("%s: a failed read", async (_, body) => {
    signedIn({ [RUN_READ()]: { body } });
    await expect(getRun("t1", "r1")).rejects.toThrow(NOT_PROPER);
  });
});

describe("the changes: what each sends, and the run each answers", () => {
  const NEW = { name: "Payroll check", tier: 2, vector: "credential_harvest", department: "Finance" };
  // [what, its route, the call, the body it sends (undefined: none), its words when its answer cannot be read]
  const CHANGES = [
    ["create", CREATE, () => createRun("t1", NEW), NEW, CREATE_UNREAD],
    ["draft with Claude", act("draft"), () => draftRun("t1", "r1", { use: "claude", events: ["ev1"] }),
      { use: "claude", events: ["ev1"] }, DRAFT_UNREAD],
    ["draft one kind, simulated", act("draft"), () => draftRun("t1", "r1", { use: "simulated", kind: "main" }),
      { use: "simulated", kind: "main" }, DRAFT_UNREAD],
    ["use a kept draft", act("draft"), () => draftRun("t1", "r1", { use: "kept", draft: "k1" }),
      { use: "kept", draft: "k1" }, DRAFT_UNREAD],
    ["approve", act("approve"), () => approveDraft("t1", "r1", "d1"), { draft: "d1" }, APPROVE_UNREAD],
    ["send", act("send"), () => sendRun("t1", "r1", true, ["d1"]), { authorized: true, drafts: ["d1"] }, SEND_UNREAD],
    ["send without the tick", act("send"), () => sendRun("t1", "r1", false, []), { authorized: false, drafts: [] },
      SEND_UNREAD],
    ["halt", act("halt"), () => haltRun("t1", "r1"), undefined, HALT_UNREAD],
    ["complete", act("complete"), () => completeRun("t1", "r1"), undefined, COMPLETE_UNREAD],
  ];

  test.each(CHANGES)("%s: sent once, with the session's proof - the run it answers is read",
    async (_, key, call, body) => {
      const server = signedIn({ [key]: { status: key === CREATE ? 201 : 200, body: SENT } });
      await expect(call()).resolves.toEqual(SENT);
      const [sent, ...more] = server.sent(key);
      expect(more).toEqual([]);
      expect(sent.headers["X-CSRF-Token"]).toBe("csrf-1");
      if (body === undefined) expect(sent.body).toBeUndefined();
      else expect(sent.json()).toEqual(body);
    });

  test.each(CHANGES)("%s: an answer of another shape - made, its answer unread",
    async (_, key, call, _body, unread) => {
      signedIn({ [key]: { body: { ...RUN, people: null } } });
      await expect(call()).rejects.toMatchObject({ code: UNREAD_CHANGE, message: unread });
    });

  test("a change of a run answered with another run: made, its answer unread", async () => {
    signedIn({ [act("approve")]: { body: RUN3 } });
    await expect(approveDraft("t1", "r1", "d1")).rejects.toMatchObject({ code: UNREAD_CHANGE });
  });

  test("a refusal is the server's own sentence", async () => {
    signedIn({ [act("send")]: refusal(422, "NOT_AUTHORISED") });
    await expect(sendRun("t1", "r1", false, ["d1"])).rejects.toMatchObject({ status: 422,
      message: sentence("NOT_AUTHORISED") });
    expect(sentence("NOT_AUTHORISED")).toBe("Sending needs the authorised tick - that this run is an authorised "
      + "exercise, as a GoPhish launch asks. Nothing was sent.");
  });
});

describe("the demo inbox's messages (GET .../sim/runs/{id}/messages, MessageOut)", () => {
  test("every message the backend gives is read, and none", async () => {
    const all = [message(PEOPLE[0], { opened_at: "2026-12-22T06:16:10Z", reported_at: "2026-12-22T06:17:00Z" }),
      message(PEOPLE[1], { link: null }), message(PEOPLE[2], { simulated: true }),
      message(PEOPLE[2], { id: "m-4", kept_from_at: "2026-12-20T14:00:00Z" })];
    signedIn({ [MESSAGES_READ()]: [{ body: all }, { body: [] }] });
    await expect(getMessages("t1", "r1")).resolves.toEqual(all);
    await expect(getMessages("t1", "r1")).resolves.toEqual([]);
  });

  test.each([
    ...["id", "employee_id", "full_name", "sender_name", "sender_address", "subject"].map((k) => [`no ${k}`,
      { [k]: null }]),
    ["no body", { body: null }],
    ...["greeting", "button_label", "sign_off"].map((k) => [`the body's ${k} missing`,
      { body: { ...PREVIEW.body, [k]: undefined } }]),
    ["the paragraphs not a list", { body: { ...PREVIEW.body, paragraphs: "one" } }],
    ["simulated not a boolean", { simulated: "no" }], ["kept_from_at not a time", { kept_from_at: "once" }],
    ["no sent_at", { sent_at: null }], ["opened_at not a time", { opened_at: true }],
    ["reported_at not a time", { reported_at: "yes" }],
  ])("%s: the whole answer is a failed read", async (_, change) => {
    signedIn({ [MESSAGES_READ()]: { body: [MESSAGES[0], message(PEOPLE[1], change)] } });
    await expect(getMessages("t1", "r1")).rejects.toThrow(NOT_PROPER);
  });

  // SR-14: the one link the backend writes (sim_runs.message_link: LANDING_FORM, then /sim/l?rid= and the rid's 22
  // characters) - React 18 still renders a `javascript:` href
  const RID = "AZaz09_-AZaz09_-AZaz09";
  test.each([`http://127.0.0.1:8000/sim/l?rid=${RID}`, `http://127.0.0.1:1/sim/l?rid=${RID}`,
    `http://127.0.0.1:65535/sim/l?rid=${RID}`, `http://[::1]:8000/sim/l?rid=${RID}`])("its link %s: read",
    async (link) => {
      expect(RID).toHaveLength(22);
      signedIn({ [MESSAGES_READ()]: { body: [message(PEOPLE[0], { link })] } });
      await expect(getMessages("t1", "r1")).resolves.toHaveLength(1);
    });

  test.each([
    ["a script", "javascript:alert(1)"], ["a script with our link in it", `javascript:alert(1)//${linkOf(PEOPLE[0])}`],
    ["a data address", "data:text/html,x"], ["https", `https://127.0.0.1:8000/sim/l?rid=${RID}`],
    ["no port", `http://127.0.0.1/sim/l?rid=${RID}`], ["port 0", `http://127.0.0.1:0/sim/l?rid=${RID}`],
    ["a port past the last", `http://127.0.0.1:65536/sim/l?rid=${RID}`],
    ["a port of six digits", `http://127.0.0.1:123456/sim/l?rid=${RID}`],
    ["another host that begins as ours", `http://127.0.0.1.evil.test:8000/sim/l?rid=${RID}`],
    ["a dot any character", `http://127a0b0c1:8000/sim/l?rid=${RID}`],
    ["localhost, the console's cookies' host", `http://localhost:8000/sim/l?rid=${RID}`],
    ["our host as a user name", `http://127.0.0.1:8000@evil.test/sim/l?rid=${RID}`],
    ["another path", `http://127.0.0.1:8000/sim/x?rid=${RID}`],
    ["another query", `http://127.0.0.1:8000/sim/l?id=${RID}`],
    ["something before it", ` http://127.0.0.1:8000/sim/l?rid=${RID}`],
    ["something after it", `http://127.0.0.1:8000/sim/l?rid=${RID}&next=http://evil.test`],
    ["a line end after it", `http://127.0.0.1:8000/sim/l?rid=${RID}\n`],
    ["a rid of 21 characters", `http://127.0.0.1:8000/sim/l?rid=${RID.slice(1)}`],
    ["a rid of 23 characters", `http://127.0.0.1:8000/sim/l?rid=${RID}A`],
    ["a rid with an escape", `http://127.0.0.1:8000/sim/l?rid=%41${RID.slice(3)}`], ["not a text", 7], ["empty", ""],
  ])("a link of another shape - %s: the whole answer refused, no link given", async (_, link) => {
    signedIn({ [MESSAGES_READ()]: { body: [MESSAGES[0], message(PEOPLE[1], { link })] } });
    await expect(getMessages("t1", "r1")).rejects.toThrow(NOT_PROPER);
  });

  const STANDS_IN = [["open", openMessage, OPEN_UNREAD], ["report", reportMessage, REPORT_UNREAD]];
  test.each(STANDS_IN)("%s: sent once with an empty body and the session's proof - the message is read",
    async (what, call) => {
      const after = message(PEOPLE[0], { opened_at: "2026-12-22T06:16:10Z" });
      const server = signedIn({ [standIn(what, PEOPLE[0])]: { body: after } });
      await expect(call("t1", "r1", "m-e1")).resolves.toEqual(after);
      expect(server.requests).toHaveLength(1);
      expect(server.requests[0].json()).toEqual({});
      expect(server.requests[0].headers["X-CSRF-Token"]).toBe("csrf-1");
    });

  test.each(STANDS_IN)("%s: an answer of another shape, with another link, or of another message - recorded, its answer "
    + "unread", async (what, call, unread) => {
    signedIn({ [standIn(what, PEOPLE[0])]: [{ body: { ...MESSAGES[0], subject: null } },
      { body: { ...MESSAGES[0], link: "javascript:alert(1)" } }, { body: MESSAGES[1] }] });
    for (let i = 0; i < 3; i += 1) {
      await expect(call("t1", "r1", "m-e1")).rejects.toMatchObject({ code: UNREAD_CHANGE, message: unread });
    }
  });

  test("a refusal is the server's own sentence", async () => {
    signedIn({ [standIn("open", PEOPLE[0])]: refusal(409, "ENDED_SO_NOT_RECORDED") });
    await expect(openMessage("t1", "r1", "m-e1")).rejects.toMatchObject({ status: 409,
      message: "This run was halted or completed already, and an ended run records nothing. Nothing was recorded." });
  });
});

describe("the live trace (GET .../sim/runs/{id}/trace, TraceOut)", () => {
  const ALL = traced(PEOPLE[0], { opened_at: "2026-12-22T06:16:10Z", clicked_at: "2026-12-22T06:16:20Z",
    longest_stay_s: 24, field_focus_at: "2026-12-22T06:16:30Z", typed_at: "2026-12-22T06:16:35Z",
    submitted_at: "2026-12-22T06:16:44Z", reported_at: "2026-12-22T06:18:00Z", compromise_depth: 22.8,
    penetration_ratio: 0.34 });

  test("every answer the backend gives is read: each signal, none of them, nobody, each status", async () => {
    const answers = [trace(SENT, [ALL, traced(PEOPLE[1])]), trace(HALTED, []), trace(COMPLETED), trace(RUN)];
    signedIn({ [TRACE_READ()]: answers.map((body) => ({ body })) });
    for (const answer of answers) await expect(getTrace("t1", "r1")).resolves.toEqual(answer);
  });

  test.each([
    ["another run's", trace({ ...SENT, id: "r9" })], ["a status the platform has not", trace(SENT, [], { status: "on" })],
    ["no as_of", trace(SENT, [], { as_of: null })], ["the people not a list", trace(SENT, null, { people: {} })],
    ["not a record", []],
    ...[["no employee_id", { employee_id: null }], ["no name", { full_name: 7 }],
      ...["sent_at", "opened_at", "clicked_at", "field_focus_at", "typed_at", "submitted_at", "reported_at"]
        .map((k) => [`${k} not a time`, { [k]: true }]),
      ["the stay not whole seconds", { longest_stay_s: 1.5 }], ["the depth a text", { compromise_depth: "15" }],
      ["no depth", { compromise_depth: null }], ["no ratio", { penetration_ratio: null }],
      ["a ratio above 1", { penetration_ratio: 1.2 }], ["a ratio below 0", { penetration_ratio: -0.1 }],
    ].map(([name, change]) => [name, trace(SENT, [traced(PEOPLE[1]), { ...ALL, ...change }])]),
  ])("%s: a failed read", async (_, body) => {
    signedIn({ [TRACE_READ()]: { body } });
    await expect(getTrace("t1", "r1")).rejects.toThrow(NOT_PROPER);
  });
});
