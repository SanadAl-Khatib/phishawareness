// Enter in the country picker's search (Phase 7b, review FX40 - A5, R1; N457): the search is a field of the
// form it serves, and Enter in a form's field submits it (the browser's implicit submission - user-event
// clicks the form's default button, as browsers do). In the picker Enter is the natural "pick this one" key,
// so there it submits nothing: neither the setting's save nor "Allow until". The form's other fields keep
// their Enter. Driven through Manage -> Settings and "To review"; only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import ManageSettings from "./ManageSettings.jsx";
import ReviewList from "./ReviewList.jsx";
import { fakeServer, signIn } from "../test/server.js";
import { setting } from "../test/signInCountries.jsx";

const FIND = "Find a country by name or code";
const CODE = "Your code from your authenticator app";

describe("the setting's save", () => {
  const PAGE = "GET /api/v1/tenants/t1/manage/sign-in-countries";
  const SAVE = "PUT /api/v1/tenants/t1/manage/sign-in-countries";
  const SCORING = { "GET /api/v1/tenants/t1/manage/settings": { body: {
    aggregation: "blend", blend_alpha: 0.5, aggregation_source: "default", alpha_source: "default",
    default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] } } };
  const FR = { code: "FR", name: "France (FR)" };
  const DE = { code: "DE", name: "Germany (DE)" };
  const IT = { code: "IT", name: "Italy (IT)" };
  // the server's answers, as the setting page's own tests build them (src/test/signInCountries.jsx)
  const BLOCK = setting({ mode: "block", countries: [FR, DE], time_zone: "Europe/Paris",
                          updated_at: "2026-11-18T08:00:00Z", updated_by: "boss@example.test",
                          your_address: { country: "FR", name: "France (FR)", second: null, second_name: null } });
  const SAVED = { body: { ...BLOCK, countries: [FR, DE, IT], updated_at: "2026-11-21T10:00:00Z", changed: true } };

  async function settingPage() {
    signIn({ role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ ...SCORING, [PAGE]: { body: BLOCK }, [SAVE]: SAVED });
    render(<ManageSettings tenantId="t1" role="org_admin" />);
    const sec = (await screen.findByRole("heading", { name: "Sign-in countries" })).closest(".panel");
    await within(sec).findByRole("button", { name: "Save sign-in countries" });
    return { server, sec, user: userEvent.setup() };
  }

  test("Enter in the search saves nothing - with the code typed, the half-done choice is not sent; the next "
       + "country is picked and the whole choice saved", async () => {
    const { server, sec, user } = await settingPage();
    await user.type(within(sec).getByLabelText(CODE), "123456");
    const search = within(sec).getByLabelText(FIND);
    await user.type(search, "ital{Enter}");
    expect(server.sent(SAVE)).toHaveLength(0);
    expect(search).toHaveFocus();
    expect(search).toHaveValue("ital");
    expect(within(sec).getByRole("alert")).toBeEmptyDOMElement();
    expect(within(sec).getByRole("button", { name: "Save sign-in countries" })).not.toHaveAttribute("aria-disabled");
    await user.click(within(sec).getByRole("checkbox", { name: "Italy (IT)" }));
    await user.click(within(sec).getByRole("button", { name: "Save sign-in countries" }));
    await waitFor(() => expect(server.sent(SAVE)).toHaveLength(1));
    expect(server.sent(SAVE)[0].json()).toEqual({ mode: "block", countries: ["FR", "DE", "IT"],
                                                  time_zone: "Europe/Paris", second_source: false, code: "123456" });
  });

  test("without the code, Enter in the search says nothing and leaves the focus in the search", async () => {
    const { server, sec, user } = await settingPage();
    const search = within(sec).getByLabelText(FIND);
    await user.type(search, "germ{Enter}");
    expect(within(sec).getByRole("alert")).toBeEmptyDOMElement();       // no "Type the code ..." either
    expect(search).toHaveFocus();
    expect(server.sent(SAVE)).toHaveLength(0);
  });

  test("Enter in the code field still saves - only the search keeps its Enter to itself", async () => {
    const { server, sec, user } = await settingPage();
    await user.type(within(sec).getByLabelText(CODE), "123456{Enter}");
    await waitFor(() => expect(server.sent(SAVE)).toHaveLength(1));
  });
});

describe("Allow until", () => {
  const LIST = "GET /api/v1/review";
  const ALLOW = "POST /api/v1/review/e1/allow";
  const US = { code: "US", name: "United States (US)" };
  const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
    kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
    at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
    country: { files: US, lookup: null, outside: [US] }, allowances: [] };
  const ALLOWED = { body: { status: "allowed", allowance: { id: "a1", scope: "listed", countries: ["US", "CA"],
                                                            until: "2026-11-25T23:00:00Z", granted_by: "admin@example.test" } } };

  async function allowDialog() {
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ [LIST]: { body: { entries: [ENTRY] } }, [ALLOW]: ALLOWED });
    render(<ReviewList role="org_admin" />);
    const user = userEvent.setup();
    const row = (await screen.findByText("ana@example.test")).closest("li");
    await user.click(within(row).getByRole("button", { name: "Allow until" }));
    return { server, user, dialog: screen.getByRole("dialog", { name: "Allow sign-ins from outside the trusted countries?" }) };
  }

  test("chosen countries: Enter in the search gives nothing - the dialog stays; the next country is picked and "
       + "the whole choice allowed", async () => {
    const { server, user, dialog } = await allowDialog();
    await user.click(within(dialog).getByRole("radio", { name: "Chosen countries" }));
    const search = within(dialog).getByLabelText(FIND);
    await user.type(search, "canad{Enter}");
    expect(server.sent(ALLOW)).toHaveLength(0);
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(search).toHaveFocus();
    expect(within(dialog).getByRole("alert")).toBeEmptyDOMElement();
    await user.click(within(dialog).getByRole("checkbox", { name: "Canada (CA)" }));
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(server.sent(ALLOW)).toHaveLength(1));
    expect(server.sent(ALLOW)[0].json()).toMatchObject({ scope: "chosen", countries: ["US", "CA"] });
  });

  test("all countries: Enter in the code field still allows", async () => {
    const { server, user, dialog } = await allowDialog();
    await user.click(within(dialog).getByRole("radio", { name: "All countries" }));
    await user.type(within(dialog).getByLabelText(CODE), "123456{Enter}");
    await waitFor(() => expect(server.sent(ALLOW)).toHaveLength(1));
    expect(server.sent(ALLOW)[0].json()).toMatchObject({ scope: "any", code: "123456" });
  });
});
