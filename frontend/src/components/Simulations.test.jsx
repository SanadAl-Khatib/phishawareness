// Phase 9c, R10-a (R10 - PLAN_PHASE9C_BUILD.md section 7; BD-03): the Simulations page - the organisation's local
// runs and the form of a new one. What is simulated is said first; the runs are listed, the newest first; a new run
// needs the super administrator's permission and a company profile (the context), a name, and one audience - a
// department or picked people, never more than ten; the server's refusals are shown as it writes them, the form as
// typed. One run, opened, is SimulationsRun.test.jsx's. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import Simulations from "./Simulations.jsx";
import { EVENTS_MAX, PEOPLE_MAX, VECTORS } from "./simulations/run.js";
import { CREATE_UNREAD } from "../simApi.js";
import { localDateTime } from "../time.js";
import { backend } from "../test/aiProvider.js";
import {
  CONTEXT, CONTEXT_READ, CREATE, HALTED, MANAGER, ROSTER, ROSTER_READ, RUN, RUNS_READ, RUN_READ, SENT, refusal, row,
  sentence,
} from "../test/simRuns.js";
import { deferred, fakeServer, signIn } from "../test/server.js";

const button = (name) => screen.getByRole("button", { name });
const noButton = (name) => expect(screen.queryByRole("button", { name })).toBeNull();
const NEW = "+ New run";

function drawn(routes = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [CONTEXT_READ]: { body: CONTEXT }, [RUNS_READ]: { body: [] },
    [ROSTER_READ]: { body: ROSTER }, ...routes });
  render(<Simulations tenantId="t1" role="operator" email={MANAGER.email} />);
  return { server, user: userEvent.setup() };
}
async function formOpen(routes) {
  const all = drawn(routes);
  await all.user.click(await screen.findByRole("button", { name: NEW }));
  await screen.findByRole("combobox", { name: "Department" });
  return all;
}

describe("the runs", () => {
  test("say what is simulated, and list each run, as the server orders them", async () => {
    const rows = [{ ...row(SENT), id: "r9", name: "Newest" }, { ...row(HALTED), id: "r8", name: "Older" },
      { ...row(RUN), id: "r7", name: "Oldest" }];
    drawn({ [RUNS_READ]: { body: rows } });
    expect(screen.getByText(/on made-up people\. Its emails go to the demo inbox on this PC - none is sent by email/))
      .toBeInTheDocument();
    const lines = within(await screen.findByRole("table")).getAllByRole("row").slice(1);
    expect(lines.map((l) => within(l).getByRole("rowheader").textContent)).toEqual(["Newest", "Older", "Oldest"]);
    expect(within(lines[0]).getAllByRole("cell").map((c) => c.textContent)).toEqual(["T2", "credential harvest",
      "running", "3", localDateTime(RUN.created_at), localDateTime(SENT.sent_at), "Open"]);
    expect(lines[1]).toHaveTextContent("halted");
    expect(lines[2]).toHaveTextContent("not sent");
  });

  test("none yet: what to do first", async () => {
    drawn();
    expect(await screen.findByText(/No runs yet\. Make one, draft its email, approve it, then send it/))
      .toBeInTheDocument();
  });

  test("a list that cannot be read: why, and Try again reads it again", async () => {
    const { user } = drawn({ [RUNS_READ]: [{ status: 500, body: { detail: "The database is down." } },
      { body: [row(RUN)] }] });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(
      "Couldn't load the runs: The database is down."));
    expect(screen.queryByText(/No runs yet/)).toBeNull();
    await user.click(button("Try again"));
    expect(await screen.findByRole("rowheader", { name: RUN.name })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
  });

  test("Open reads the run; Back comes back to the list, read again", async () => {
    const { server, user } = drawn({ [RUNS_READ]: [{ body: [row(RUN)] }, { body: [row(SENT)] }],
      [RUN_READ()]: { body: RUN } });
    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByRole("heading", { level: 2, name: RUN.name })).toBeInTheDocument();
    expect(server.sent(RUN_READ())).toHaveLength(1);
    await user.click(button("Back to the runs"));
    expect(await screen.findByRole("row", { name: /Payroll check.*running/ })).toBeInTheDocument();
    expect(server.sent(RUNS_READ)).toHaveLength(2);
  });

  // stale information (the thirteenth check's SM-10)
  test("Back reads what a new run needs again too: a number lowered meanwhile is the form's", async () => {
    const { user } = drawn({ [RUNS_READ]: { body: [row(RUN)] }, [RUN_READ()]: { body: RUN },
      [CONTEXT_READ]: [{ body: CONTEXT }, { body: { ...CONTEXT, per_run_cap: 2 } }] });
    await user.click(await screen.findByRole("button", { name: "Open" }));
    await screen.findByRole("heading", { level: 2, name: RUN.name });
    await user.click(button("Back to the runs"));
    await user.click(await screen.findByRole("button", { name: NEW }));
    expect(await screen.findByText(/^At most 2 people a run/)).toBeInTheDocument();
  });

  test("a list that answers late never replaces a newer one", async () => {
    const held = deferred();
    const { server, user } = drawn({ [RUNS_READ]: [{ body: [row(RUN)] }], [RUN_READ()]: { body: RUN } });
    const back = async (answer) => {
      await user.click(await screen.findByRole("button", { name: "Open" }));
      await screen.findByRole("heading", { level: 2, name: RUN.name });
      server.on(RUNS_READ, answer);
      await user.click(button("Back to the runs"));
    };
    await back(() => held.promise);
    await back({ body: [row(SENT)] });
    expect(await screen.findByRole("row", { name: /Payroll check.*running/ })).toBeInTheDocument();
    held.resolve({ body: [row(RUN)] });
    await new Promise((resolve) => { setTimeout(resolve, 20); });
    expect(screen.getByRole("row", { name: /Payroll check.*running/ })).toBeInTheDocument();
  });

  test("a run that cannot be read: why, and Try again", async () => {
    const { user } = drawn({ [RUNS_READ]: { body: [row(RUN)] },
      [RUN_READ()]: [{ status: 404, body: { detail: "run not found" } }, { body: RUN }] });
    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByText("Couldn't load the run: run not found")).toBeInTheDocument();
    await user.click(button("Try again"));
    expect(await screen.findByRole("heading", { level: 2, name: RUN.name })).toBeInTheDocument();
  });
});

describe("what a new run needs (the context)", () => {
  test.each([
    ["not allowed", { ...CONTEXT, ticked: false }, /the super administrator has not allowed this organisation/],
    ["no company profile", { ...CONTEXT, profile: null }, /this organisation has no company profile/],
  ])("%s: said, no new run - and Check again reads it again", async (_, context, words) => {
    const { user } = drawn({ [CONTEXT_READ]: [{ body: context }, { body: CONTEXT }] });
    expect(await screen.findByText(words)).toBeInTheDocument();
    noButton(NEW);
    await user.click(button("Check again"));
    expect(await screen.findByRole("button", { name: NEW })).toBeInTheDocument();
    expect(screen.queryByText(words)).toBeNull();
  });

  test("a context that cannot be read: said, no new run, the runs still listed", async () => {
    const { user } = drawn({ [CONTEXT_READ]: [{ status: 500, body: { detail: "The database is down." } },
      { body: CONTEXT }], [RUNS_READ]: { body: [row(RUN)] } });
    expect(await screen.findByText(/Couldn't read what a new run needs: The database is down\./)).toBeInTheDocument();
    expect(await screen.findByRole("rowheader", { name: RUN.name })).toBeInTheDocument();
    noButton(NEW);
    await user.click(button("Try again"));
    expect(await screen.findByRole("button", { name: NEW })).toBeInTheDocument();
  });
});

describe("a new run", () => {
  test("its bounds and its vectors are the server's", () => {
    expect(backend("api", "sim_runs.py")).toContain(`\nMAX_PEOPLE = ${PEOPLE_MAX} `);
    expect(backend("ai", "prompt.py")).toContain(`\nEVENTS_MAX = ${EVENTS_MAX} `);
    expect(backend("api", "sim_schemas.py")).toContain(`\nLOCAL_VECTORS = (${Object.keys(VECTORS)
      .map((v) => `"${v}"`).join(", ")})`);
  });

  test("a department: its active people counted; made, it opens as a draft", async () => {
    const { server, user } = await formOpen({ [CREATE]: { status: 201, body: RUN } });
    expect(within(screen.getByRole("combobox", { name: "Department" })).getAllByRole("option")
      .map((o) => o.textContent)).toEqual(["Choose a department", "Finance - 3 people", "Operations - 1 person"]);
    expect(screen.getByText(/^At most 10 people a run\. Only active, made-up people/))
      .toHaveTextContent("every address on a reserved domain (.example, .test, .invalid or .localhost)");
    await user.type(screen.getByRole("textbox", { name: "Name" }), "  Payroll check ");
    await user.selectOptions(screen.getByRole("combobox", { name: "Tier" }), "Tier 2 - role-based");
    await user.selectOptions(screen.getByRole("combobox", { name: "Department" }), "Finance");
    await user.click(button("Make the run"));
    expect(await screen.findByRole("heading", { level: 2, name: RUN.name })).toBeInTheDocument();
    expect(server.sent(CREATE).map((r) => r.json())).toEqual([{ name: "Payroll check", tier: 2,
      vector: "credential_harvest", department: "Finance" }]);
    expect(server.sent(RUN_READ())).toHaveLength(0);                 // the answer is the run
  });

  test("picked people: found by name or department, taken back - their ids alone are sent", async () => {
    const { server, user } = await formOpen({ [CREATE]: { status: 201, body: RUN } });
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Two people");
    await user.selectOptions(screen.getByRole("combobox", { name: "Attack vector" }), "link_only");
    await user.click(screen.getByRole("radio", { name: "People you pick" }));
    expect(screen.queryByRole("combobox", { name: "Department" })).toBeNull();
    expect(screen.getAllByRole("checkbox").map((c) => c.closest("label").textContent.trim())).toEqual(
      ["Ana Lima Finance", "Ben Okoro Finance", "Cy Tran Finance", "Dee Park Operations"]);     // active, by name
    await user.click(screen.getByRole("checkbox", { name: /Ana Lima/ }));
    await user.type(screen.getByRole("searchbox", { name: "Find people" }), "operat");
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    await user.click(screen.getByRole("checkbox", { name: /Dee Park/ }));
    await user.clear(screen.getByRole("searchbox", { name: "Find people" }));
    await user.click(screen.getByRole("checkbox", { name: /Cy Tran/ }));
    expect(screen.getByRole("group", { name: "3 of at most 10 picked" })).toBeInTheDocument();
    await user.click(button("Remove Cy Tran"));
    await user.click(button("Make the run"));
    await screen.findByRole("heading", { level: 2, name: RUN.name });
    expect(server.sent(CREATE)[0].json()).toEqual({ name: "Two people", tier: 1, vector: "link_only",
      employee_ids: ["e1", "e4"] });
  });

  test("two people of one name are told apart by their address, among those found and those picked", async () => {
    const twins = [{ ...ROSTER[0], id: "e7", full_name: "Dana Khalil", email: "dana.khalil.3@contoso.example" },
      { ...ROSTER[0], id: "e8", full_name: "Dana  Khalil", email: "dana.khalil.9@contoso.example" }];
    const { user } = await formOpen({ [ROSTER_READ]: { body: [...ROSTER, ...twins] } });
    await user.click(screen.getByRole("radio", { name: "People you pick" }));
    const found = screen.getAllByRole("checkbox").map((c) => c.closest("label").textContent.trim());
    expect(found).toContain("Ana Lima Finance");
    expect(found).toContain("Dana Khalil Finance, dana.khalil.3@contoso.example");
    expect(found).toContain("Dana  Khalil Finance, dana.khalil.9@contoso.example");
    await user.click(screen.getByRole("checkbox", { name: /dana\.khalil\.9/ }));
    expect(button("Remove Dana Khalil, dana.khalil.9@contoso.example")).toBeInTheDocument();
  });

  test("never more than ten people: a larger department cannot be chosen, an eleventh person cannot be ticked",
    async () => {
      const many = Array.from({ length: 14 }, (_, i) => ({ ...ROSTER[0], id: `m${i}`, department: "Support",
        full_name: `Person ${String(i).padStart(2, "0")}` }));
      const { user } = await formOpen({ [ROSTER_READ]: { body: [...ROSTER, ...many] } });
      expect(screen.getByRole("option", { name: "Support - 14 people, too many for a run: pick people instead" }))
        .toBeDisabled();
      expect(screen.getByRole("option", { name: "Finance - 3 people" })).toBeEnabled();
      await user.click(screen.getByRole("radio", { name: "People you pick" }));
      await user.type(screen.getByRole("searchbox", { name: "Find people" }), "support");
      expect(screen.getAllByRole("checkbox")).toHaveLength(12);
      expect(screen.getByText("2 more - type a name or a department to find them.")).toBeInTheDocument();
      for (const box of screen.getAllByRole("checkbox").slice(0, 10)) await user.click(box);
      expect(screen.getAllByRole("checkbox").map((c) => c.disabled)).toEqual([...Array(10).fill(false), true, true]);
    });

  // F-b's `per_run_cap`: the people a run may have now, what the create holds it to
  test("a lower number saved: said, the departments above it not offered, and no more than it can be picked",
    async () => {
      const { user } = await formOpen({ [CONTEXT_READ]: { body: { ...CONTEXT, per_run_cap: 2 } } });
      expect(screen.getByText(/^At most 2 people a run, the number the super administrator saved\./)).toBeInTheDocument();
      expect(screen.getByRole("option", { name: "Finance - 3 people, too many for a run: pick people instead" }))
        .toBeDisabled();
      expect(screen.getByRole("option", { name: "Operations - 1 person" })).toBeEnabled();
      await user.click(screen.getByRole("radio", { name: "People you pick" }));
      expect(screen.getByRole("group", { name: "0 of at most 2 picked" })).toBeInTheDocument();
      await user.click(screen.getByRole("checkbox", { name: /Ana Lima/ }));
      await user.click(screen.getByRole("checkbox", { name: /Cy Tran/ }));
      expect(screen.getAllByRole("checkbox").map((c) => c.disabled)).toEqual([false, true, false, true]);
    });

  test("a server that does not say it: at most ten, and that it may be fewer", async () => {
    const { per_run_cap: _, ...older } = CONTEXT;
    await formOpen({ [CONTEXT_READ]: { body: older } });
    expect(screen.getByText(/^At most 10 people a run - fewer when the super administrator saved a lower number\./))
      .toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Finance - 3 people" })).toBeEnabled();
  });

  test("the button waits for a name and an audience", async () => {
    const { user } = await formOpen();
    expect(button("Make the run")).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Name" }), "   ");
    await user.selectOptions(screen.getByRole("combobox", { name: "Department" }), "Finance");
    expect(button("Make the run")).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Payroll");
    expect(button("Make the run")).toBeEnabled();
    await user.click(screen.getByRole("radio", { name: "People you pick" }));
    expect(button("Make the run")).toBeDisabled();                       // nobody is picked yet
  });

  test("a refusal is the server's sentence, the form as typed; it is asked once at a time", async () => {
    const held = deferred();
    const { server, user } = await formOpen({ [CREATE]: () => held.promise });
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Payroll");
    await user.selectOptions(screen.getByRole("combobox", { name: "Department" }), "Finance");
    await user.click(button("Make the run"));
    await user.click(await screen.findByRole("button", { name: "Making the run..." }));
    held.resolve(refusal(422, "DEPARTMENT_TOO_BIG", { n: 3, cap: 2 }));
    expect(await screen.findByText(sentence("DEPARTMENT_TOO_BIG", { n: 3, cap: 2 }))).toBeInTheDocument();
    expect(sentence("DEPARTMENT_TOO_BIG", { n: 3, cap: 2 })).toBe("The department has 3 active people, and a run takes "
      + "at most 2 - pick people instead. Nothing was made.");
    expect(server.sent(CREATE)).toHaveLength(1);
    expect(screen.getByRole("textbox", { name: "Name" })).toHaveValue("Payroll");
    expect(button("Make the run")).toBeEnabled();
  });

  test("an answer that cannot be read: never called a failure - the list, read again, says", async () => {
    const { server, user } = await formOpen({ [CREATE]: { status: 201, body: { id: "r1" } },
      [RUNS_READ]: [{ body: [] }, { body: [row(RUN)] }] });
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Payroll");
    await user.selectOptions(screen.getByRole("combobox", { name: "Department" }), "Finance");
    await user.click(button("Make the run"));
    expect(await screen.findByRole("rowheader", { name: RUN.name })).toBeInTheDocument();
    expect(screen.getByText(CREATE_UNREAD)).toBeInTheDocument();
    noButton("Make the run");
    expect(server.sent(CREATE)).toHaveLength(1);
  });

  // a create may wait for another writer of the organisation (SM-4): what is opened meanwhile stays open
  describe("its answer comes when the form is gone", () => {
    const other = { ...RUN, id: "r9", name: "Second run" };
    async function asked(routes) {
      const held = deferred();
      const all = await formOpen({ [CREATE]: () => held.promise, [RUNS_READ]: [{ body: [row(other)] },
        { body: [row(RUN), row(other)] }], [RUN_READ("r9")]: { body: other }, ...routes });
      await all.user.type(screen.getByRole("textbox", { name: "Name" }), "Payroll check");
      await all.user.selectOptions(screen.getByRole("combobox", { name: "Department" }), "Finance");
      await all.user.click(button("Make the run"));
      return { ...all, held };
    }

    test("another run opened meanwhile stays on the screen; the new one is in the list", async () => {
      const { user, held } = await asked();
      await user.click(screen.getByRole("button", { name: "Open" }));
      expect(await screen.findByRole("heading", { level: 2, name: "Second run" })).toBeInTheDocument();
      held.resolve({ status: 201, body: RUN });
      await new Promise((resolve) => { setTimeout(resolve, 20); });
      expect(screen.getByRole("heading", { level: 2, name: "Second run" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { level: 2, name: RUN.name })).toBeNull();
      await user.click(button("Back to the runs"));
      expect(await screen.findByRole("rowheader", { name: RUN.name })).toBeInTheDocument();
      expect(screen.queryByText(/was made all the same/)).toBeNull();
    });

    test("cancelled meanwhile: it does not open - the list, read again, has it, and that is said", async () => {
      const { user, held } = await asked();
      await user.click(button("Cancel"));
      held.resolve({ status: 201, body: RUN });
      expect(await screen.findByText('"Payroll check" was made all the same: it is in the list below.'))
        .toBeInTheDocument();
      expect(await screen.findByRole("rowheader", { name: RUN.name })).toBeInTheDocument();
      expect(screen.getByRole("heading", { level: 2, name: "Runs" })).toBeInTheDocument();
    });

    test("cancelled, and its answer cannot be read: the list is read again, and that is said", async () => {
      const { server, user, held } = await asked();
      await user.click(button("Cancel"));
      held.resolve({ status: 201, body: {} });
      expect(await screen.findByText(CREATE_UNREAD)).toBeInTheDocument();
      expect(server.sent(RUNS_READ)).toHaveLength(2);
    });
  });

  test("a roster that cannot be read: why, and Try again", async () => {
    const { user } = drawn({ [ROSTER_READ]: [{ status: 500, body: { detail: "The database is down." } },
      { body: ROSTER }] });
    await user.click(await screen.findByRole("button", { name: NEW }));
    expect(await screen.findByText("Couldn't load the people: The database is down.")).toBeInTheDocument();
    await user.click(button("Try again"));
    expect(await screen.findByRole("combobox", { name: "Department" })).toBeInTheDocument();
  });

  test("Tier 3 says who writes to someone with no manager; Cancel closes the form", async () => {
    const { user } = await formOpen();
    expect(screen.queryByText(/no manager on file gets a Tier 2 email/)).toBeNull();
    await user.selectOptions(screen.getByRole("combobox", { name: "Tier" }), "3");
    expect(screen.getByText(/no manager on file gets a Tier 2 email/)).toBeInTheDocument();
    await user.click(button("Cancel"));
    noButton("Make the run");
  });
});
