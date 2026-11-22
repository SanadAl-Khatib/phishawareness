// The Security page's countries (Phase 7b, N195, N205, N339; step 8 item 4):
// each event of "What was noticed" says where its network was - the
// registries' answer, and the lookup service's when it differs - and, at a
// sign-in from outside the trusted countries, what was outside. Where a lookup
// answer is shown the page carries IPinfo's credit line. Only fetch is replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import SecurityPanel from "./SecurityPanel.jsx";
import { localDateTime } from "../time.js";
import { fakeServer, signIn } from "../test/server.js";

const PAGE = "GET /api/v1/security";
const AT = "2026-11-18T08:15:00Z";
const US = { code: "US", name: "United States (US)" };
const CA = { code: "CA", name: "Canada (CA)" };
const FR = { code: "FR", name: "France (FR)" };
const HERE = { id: "s-here", app: "console", this_one: true, browser: "Firefox", network: "2.1.2.0/24",
               signed_in_at: AT, last_seen_at: AT };
const event = (kind, country, extra = {}) => ({ kind, app: "console", browser: "Firefox", network: "3.200.1.0/24",
                                                at: AT, count: 1, waiting: false, country, ...extra });
const page = (...events) => ({ body: { sessions: [HERE], unfinished: [], devices: [], sign_ins: [], events,
                                       wrong_passwords: [] } });

function panel(answer) {
  signIn({ email: "op@example.test", role: "operator" });
  fakeServer({ [PAGE]: answer });
  render(<SecurityPanel role="operator" />);
}
const noticed = async () => within(await screen.findByRole("region", { name: "What was noticed" }))
  .getAllByRole("listitem").map((li) => li.textContent);

test("each event says where its network was - and, from outside the trusted countries, what was outside",
  async () => {
    panel(page(event("blocked_country", { files: US, lookup: null, outside: [US] }),
               event("outside_country", { files: FR, lookup: CA, outside: [CA] }),
               event("new_device", { files: FR, lookup: null, outside: [] }, { network: "2.1.2.0/24" }),
               event("new_network", null, { network: null })));
    expect(await noticed()).toEqual([
      "Stopped: a sign-in from outside the countries your organisation trusts "
        + `Console, Firefox, network 3.200.1.0/24. ${localDateTime(AT)}. Where: United States (US). `
        + "Outside the trusted countries: United States (US).",
      "Signed in from outside the countries your organisation trusts "
        + `Console, Firefox, network 3.200.1.0/24. ${localDateTime(AT)}. Where: registered in France (FR); the lookup `
        + "service places it in Canada (CA). Outside the trusted countries: Canada (CA).",
      `Signed in from a new device Console, Firefox, network 2.1.2.0/24. ${localDateTime(AT)}. Where: France (FR).`,
      `Signed in from a new network Console, Firefox, unknown network. ${localDateTime(AT)}.`,
    ]);
    const credit = screen.getByText((_, el) => el?.tagName === "P"
      && el.textContent === "IP address data is powered by IPinfo");
    expect(within(credit).getByRole("link", { name: "IPinfo" })).toHaveAttribute("href", "https://ipinfo.io");
  });

test("no lookup answer shown - the same as the registries', or none - no credit line", async () => {
  panel(page(event("blocked_country", { files: US, lookup: US, outside: [US] }),
             event("outside_country", { files: US, lookup: { code: "none", name: "none" }, outside: [US] })));
  expect((await noticed())[0]).toContain("Where: United States (US).");
  expect((await noticed())[1]).toContain("Where: United States (US).");
  expect(screen.queryByText(/powered by/)).toBeNull();
});
