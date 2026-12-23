// Manage -> Campaigns -> Edit (the user's answer at the gate of 23 December 2026: "Small form in Campaigns now"; design
// calls N3942 to N3946). A GoPhish sync gives a campaign it does not know Tier 2 and credential harvest, and until now
// nothing in the console could correct that, although the tier moves people's scores. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { expectAccessible } from "../test/axe.js";
import { deferred, fakeServer } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";

const M = "/api/v1/tenants/t1/manage";
const LIST = `GET ${M}/campaigns`;
const SAVE = `PATCH ${M}/campaigns/c1`;
const SYNCED = { id: "c1", name: "Invoice lure", tier: 2, attack_vector: "credential_harvest", status: "running",
  scheduled_at: null, external_ref: "41", created_at: "2026-12-20T09:00:00Z", targets: 12, events: 5, sent: 12,
  local_run: false, notice: null };
const LOCAL = { ...SYNCED, id: "c2", name: "Parcel notice", external_ref: null };
const RUN = { ...SYNCED, id: "r1", name: "Payroll check", external_ref: null, local_run: true };
const REFUSED = { status: 422, body: { detail: "a GoPhish campaign sends one template and one landing page - choose its "
  + "real attack vector instead of 'mixed'" } };
const SCORES = "A new tier can change the scores of the people in this campaign at the next Recompute, or at the nightly "
  + "one. A new attack vector changes no score; it moves the \"reached\" percentage in their details, also at "
  + "the next Recompute.";

const rowOf = async (name) => within((await screen.findByRole("rowheader", { name })).closest("tr"));
const choices = (select) => within(select).getAllByRole("option").map((o) => o.textContent);

async function open(routes, name = "Invoice lure") {
  const server = fakeServer(routes);
  const { container } = render(<div className="shell"><main><ManageCampaigns tenantId="t1" /></main></div>);
  const user = userEvent.setup();
  const from = (await rowOf(name)).getByRole("button", { name: "Edit" });
  const regions = [screen.getByRole("status"), ...screen.getAllByRole("alert")];
  await user.click(from);
  const dialog = screen.getByRole("dialog", { name: `Edit "${name}"` });
  return { server, user, container, from, regions, dialog, tier: within(dialog).getByRole("combobox", { name: "Tier" }),
           vector: within(dialog).getByRole("combobox", { name: "Attack vector" }),
           save: within(dialog).getByRole("button", { name: "Save" }) };
}
const closed = () => waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

describe("the form", () => {
  test("beside Delete on every campaign's row, but not on a local run's: its tier and vector are its own", async () => {
    fakeServer({ [LIST]: { body: [SYNCED, LOCAL, RUN] } });
    render(<ManageCampaigns tenantId="t1" />);
    for (const name of ["Invoice lure", "Parcel notice"]) {
      const row = await rowOf(name);
      expect(row.getAllByRole("button").map((b) => b.textContent)).toEqual(["Edit", "Delete"]);
      expect(row.getByRole("button", { name: "Edit" })).toHaveAccessibleDescription(name);
    }
    expect((await rowOf("Payroll check")).getAllByRole("button").map((b) => b.textContent)).toEqual(["Delete"]);
  });

  test("shows what the campaign has, in the new campaign's own words, and says what a change does to the scores", async () => {
    const { user, container, dialog, tier, vector } = await open({ [LIST]: { body: [SYNCED, LOCAL] } }, "Parcel notice");
    expect(tier).toHaveFocus();
    expect(tier).toHaveDisplayValue("Tier 2 - role-based");
    expect(vector).toHaveDisplayValue("credential harvest");
    expect(dialog).toHaveAccessibleDescription(SCORES);
    await expectAccessible(container);
    const said = [choices(tier), choices(vector)];
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "+ New campaign" }));
    expect(said).toEqual(["Tier", "Attack vector"].map((name) => choices(screen.getByRole("combobox", { name }))));
  });

  test("\"mixed\" is offered to a campaign with no GoPhish number, and to one with a number only where it has it", async () => {
    fakeServer({ [LIST]: { body: [SYNCED, LOCAL, { ...SYNCED, id: "c3", name: "Old link", attack_vector: "mixed" }] } });
    render(<ManageCampaigns tenantId="t1" />);
    const user = userEvent.setup();
    for (const [name, offered, now] of [["Invoice lure", false, "credential harvest"],
      ["Parcel notice", true, "credential harvest"], ["Old link", true, "mixed"]]) {
      await user.click((await rowOf(name)).getByRole("button", { name: "Edit" }));
      const vector = within(screen.getByRole("dialog")).getByRole("combobox", { name: "Attack vector" });
      expect(choices(vector).includes("mixed"), name).toBe(offered);
      expect(vector).toHaveDisplayValue(now);
      await user.keyboard("{Escape}");
    }
  });
});

describe("Save", () => {
  test.each([
    ["the tier", { tier: 3 }, "Tier 3. Scores refresh on Recompute."],
    ["the vector", { attack_vector: "attachment_download" }, "attachment download. Their details refresh on Recompute."],
    ["both", { tier: 1, attack_vector: "link_only" }, "Tier 1, link only. Scores refresh on Recompute."],
  ])("sends only what changed - %s -, says it in the status line, and gives the row's button the focus", async (_, change, said) => {
    const saved = { ...SYNCED, ...change };
    const { server, user, from, regions, tier, vector, save } = await open({
      [LIST]: [{ body: [SYNCED] }, { body: [saved] }], [SAVE]: { body: saved } });
    if (change.tier) await user.selectOptions(tier, String(change.tier));
    if (change.attack_vector) await user.selectOptions(vector, change.attack_vector);
    await user.click(save);
    await waitFor(() => expect(regions[0]).toHaveTextContent(`Saved "Invoice lure": ${said}`));
    expect(server.sent(SAVE).map((r) => r.json())).toEqual([change]);
    await closed();
    expect(from).toHaveFocus();
    expect(from).not.toHaveAttribute("aria-disabled");
    const cells = (await rowOf("Invoice lure")).getAllByRole("cell").map((c) => c.textContent);
    expect(cells.slice(0, 2)).toEqual([`T${saved.tier}`, saved.attack_vector.replace(/_/g, " ")]);
  });

  // chat 77 (N3948): the row may be older than the campaign - somebody else has set Tier 3 meanwhile
  test("with nothing changed closes, sends nothing, and reads the list again", async () => {
    const { server, user, from, tier, save } = await open({
      [LIST]: [{ body: [SYNCED] }, { body: [{ ...SYNCED, tier: 3 }] }] });
    await user.selectOptions(tier, "3");
    await user.selectOptions(tier, "2");
    await user.click(save);
    await closed();
    expect(from).toHaveFocus();
    expect(await screen.findByRole("cell", { name: "T3" })).toBeInTheDocument();
    expect(server.requests.map((r) => r.method)).toEqual(["GET", "GET"]);
  });

  test("the row has what was saved, even where the list cannot be read again", async () => {
    const { user, tier, save } = await open({
      [LIST]: [{ body: [SYNCED] }, { status: 500, body: { detail: "The list could not be read." } }],
      [SAVE]: { body: { ...SYNCED, tier: 3 } } });
    await user.selectOptions(tier, "3");
    await user.click(save);
    await closed();
    expect(await screen.findByText("The list could not be read.")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "T3" })).toBeInTheDocument();
  });

  test("refused: the dialog says why, what was chosen stays, and it can be tried again", async () => {
    const { server, user, container, dialog, tier, vector, save } = await open({ [LIST]: { body: [SYNCED] },
      [SAVE]: [REFUSED, { body: { ...SYNCED, tier: 3 } }] });
    const alert = within(dialog).getByRole("alert");            // there before what it says
    await user.selectOptions(tier, "3");
    await user.click(save);
    await waitFor(() => expect(alert).toHaveTextContent(REFUSED.body.detail));
    expect(tier).toHaveDisplayValue("Tier 3 - manager impersonation");
    expect(vector).toHaveDisplayValue("credential harvest");
    expect(save).toHaveFocus();
    await expectAccessible(container);
    await user.click(save);
    await closed();
    expect(server.sent(SAVE).map((r) => r.json())).toEqual([{ tier: 3 }, { tier: 3 }]);
  });

  test("on its way: every control waits, aria-disabled and never disabled, and nothing more is sent", async () => {
    const held = deferred();
    const { server, user, dialog, tier, vector, save } = await open({ [LIST]: { body: [SYNCED] },
      [SAVE]: () => held.promise });
    await user.selectOptions(tier, "3");
    await user.click(save);
    expect(save).toHaveTextContent("Saving...");
    expect(save).toHaveFocus();
    for (const control of [tier, vector, ...within(dialog).getAllByRole("button")]) {
      expect(control).toHaveAttribute("aria-disabled", "true");
      expect(control).not.toBeDisabled();
    }
    await user.click(save);
    await user.selectOptions(tier, "1");
    await user.selectOptions(vector, "chatbot");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await user.keyboard("{Escape}");
    expect(tier).toHaveDisplayValue("Tier 3 - manager impersonation");
    expect(vector).toHaveDisplayValue("credential harvest");
    expect(dialog).toBeInTheDocument();
    held.resolve({ body: { ...SYNCED, tier: 3 } });
    await closed();
    expect(server.sent(SAVE).map((r) => r.json())).toEqual([{ tier: 3 }]);
  });
});

test("Cancel leaves the campaign as it is, and the form opens again with what the campaign has", async () => {
  const { server, user, from, dialog, tier } = await open({ [LIST]: { body: [SYNCED] } });
  await user.selectOptions(tier, "1");
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await closed();
  expect(from).toHaveFocus();
  await user.click(from);
  expect(screen.getByRole("combobox", { name: "Tier" })).toHaveDisplayValue("Tier 2 - role-based");
  expect(server.requests.map((r) => r.method)).toEqual(["GET"]);
});

test("one row action at a time: Edit waits for a status being saved, and the saved campaign's row for the list", async () => {
  const status = deferred();
  const list = deferred();
  const saved = { ...SYNCED, status: "completed" };
  const server = fakeServer({ [LIST]: { body: [SYNCED] }, [SAVE]: () => status.promise });
  render(<div className="shell"><main><ManageCampaigns tenantId="t1" /></main></div>);
  const user = userEvent.setup();
  const edit = (await rowOf("Invoice lure")).getByRole("button", { name: "Edit" });
  await user.selectOptions(screen.getByRole("combobox", { name: "Status of Invoice lure" }), "completed");
  expect(edit).toHaveAttribute("aria-disabled", "true");
  await user.click(edit);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  server.on(LIST, { body: [saved] });
  status.resolve({ body: saved });
  await waitFor(() => expect(edit).not.toHaveAttribute("aria-disabled"));
  // saved, and the list read again: until it is there the row still shows the old tier, so it opens no form
  server.on(SAVE, { body: { ...saved, tier: 3 } });
  server.on(LIST, () => list.promise);
  await user.click(edit);
  await user.selectOptions(screen.getByRole("combobox", { name: "Tier" }), "3");
  await user.click(screen.getByRole("button", { name: "Save" }));
  await closed();
  await user.click(edit);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  list.resolve({ body: [{ ...saved, tier: 3 }] });
  await waitFor(() => expect(edit).not.toHaveAttribute("aria-disabled"));
  await user.click(edit);
  expect(screen.getByRole("combobox", { name: "Tier" })).toHaveDisplayValue("Tier 3 - manager impersonation");
});
