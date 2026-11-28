// The setting page's tests (Manage -> Settings, "Sign-in countries" - Phase
// 7b; the review fixes of chat 47): the answers of GET and PUT
// .../manage/sign-in-countries as the server gives them (backend
// SignInCountriesOut), and the page driven through Manage -> Settings by an
// administrator - only fetch is replaced (server.js).
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ManageSettings from "../components/ManageSettings.jsx";
import { fakeServer, signIn } from "./server.js";

export const PAGE = "GET /api/v1/tenants/t1/manage/sign-in-countries";
export const SAVE = "PUT /api/v1/tenants/t1/manage/sign-in-countries";
const SCORING = { "GET /api/v1/tenants/t1/manage/settings": { body: {
  aggregation: "blend", blend_alpha: 0.5, aggregation_source: "tenant", alpha_source: "tenant",
  default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] } } };
export const FR = { code: "FR", name: "France (FR)" };
export const JO = { code: "JO", name: "Jordan (JO)" };
// the lookup's state: no service on this server / IPinfo Lite set up
export const LOOKUP = { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                        credit_url: "https://ipinfo.io", service: false, last_answer: null, not_asked_yesterday: 0 };
export const SERVICE = { ...LOOKUP, service: true };
export const setting = (extra = {}) => ({
  tenant_id: "t1", mode: "off", countries: [], time_zone: null, second_source: false, updated_at: null,
  updated_by: null, your_address: { country: "JO", name: "Jordan (JO)", second: null, second_name: null },
  data: { has_data: true, date: "2026-11-10", is_old: false }, install_off: false, install_switch_unknown: false,
  lookup_service: false, warning: null, lookup: LOOKUP, changed: false,                // changed: a PUT's (N503)
  portal_token: true, portal_read_at: null, ...extra });                               // the portal's reads (N501)
// Alert, Jordan trusted, saved earlier by another administrator; a lookup service on this server
export const ALERT_JO = setting({ mode: "alert", countries: [JO], time_zone: "Asia/Amman", lookup_service: true,
                                  lookup: SERVICE, updated_at: "2026-11-18T08:00:00Z",
                                  updated_by: "boss@example.test" });

export const CODE = "Your code from your authenticator app";
export const ZONE = "Your organisation's time zone";
export const TICK = "Also check with IPinfo Lite - the network part of each new address is sent to it.";
export const CREDIT = "IP address data is powered by IPinfo";

export function page(routes = {}, role = "org_admin") {
  signIn({ role });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...SCORING, [PAGE]: { body: setting() }, ...routes });
  render(<ManageSettings tenantId="t1" role={role} />);
  return { server, user: userEvent.setup() };
}
// the section, once it has loaded
export async function section() {
  const heading = await screen.findByRole("heading", { name: "Sign-in countries" });
  const panel = heading.closest(".panel");
  await within(panel).findByRole("button", { name: "Save sign-in countries" });
  return panel;
}
// a paragraph of the section whose whole text is `text` - null when there is none
export const paragraph = (sec, text) => within(sec)
  .queryByText((_, el) => el?.tagName === "P" && el.textContent === text);
export const typeCode = (user, sec, code = "123456") => user.type(within(sec).getByLabelText(CODE), code);
export const save = (user, sec) => user.click(within(sec).getByRole("button", { name: "Save sign-in countries" }));
