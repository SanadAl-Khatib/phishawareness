// The running session's line under Block (Phase 7b, review FX45 - AQ1; N462): "This network is outside the
// countries your organisation trusts ..." is said in an alert region that is on the page from the start - as the
// console's other live regions, and as the portal page's #outside - so its words are announced when they appear
// (a region mounted with its text already in it may not be). Empty, it shows nothing; when a request goes through
// again it empties, and stays. Only fetch is replaced (src/test/server.js).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import App from "./App.jsx";
import { getSummary } from "./api.js";
import { fakeServer, signIn } from "./test/server.js";

const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
const OUTSIDE_SAID = "This network is outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told.";
const OUTSIDE = { status: 401, body: { detail: OUTSIDE_SAID, code: "outside_country" } };
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };

test("the line is said in an alert region on the page from the start - empty and unseen until then, and again "
     + "once a request goes through", async () => {
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  const server = fakeServer({
    [SUMMARY]: { body: SCORES },
    "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
  });
  render(<App />);
  expect(await screen.findByText("Employees scored")).toBeInTheDocument();
  const main = screen.getByRole("main");
  // FR1 (RS2) - changed on purpose: the line is SAID by an alert region outside the shell, which never goes inert
  // (the phone drawer makes the page inert), and SEEN in a banner in the page; one element was both
  const outsideMain = () => screen.getAllByRole("alert").filter((r) => !r.closest("main"));
  const regions = outsideMain();                                // there before anything is refused
  expect(regions.map((r) => r.textContent)).toContain("");
  server.on(SUMMARY, OUTSIDE);
  await getSummary("t1").catch(() => {});
  const said = await waitFor(() => {
    const region = outsideMain().find((r) => r.textContent === OUTSIDE_SAID);
    expect(region).toBeDefined();
    return region;
  });
  expect(regions).toContain(said);                              // the same region: its new words are announced
  expect(said).toHaveClass("sr-only");
  const seen = within(main).getByText(OUTSIDE_SAID);
  expect(seen).toHaveClass("banner", "banner-error");
  expect(seen).not.toHaveAttribute("role");                     // seen, not said twice
  server.on(SUMMARY, { body: SCORES });
  await getSummary("t1");
  await waitFor(() => expect(said).toBeEmptyDOMElement());
  expect(said).toBeInTheDocument();                             // emptied, not gone: ready for the next time
  expect(seen).toBeEmptyDOMElement();
  expect(seen).not.toHaveClass("banner");                       // and nothing shows
});
