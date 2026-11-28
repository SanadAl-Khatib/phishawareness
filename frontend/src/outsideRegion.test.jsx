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
  const regions = within(main).queryAllByRole("alert");        // there before anything is refused
  server.on(SUMMARY, OUTSIDE);
  await getSummary("t1").catch(() => {});
  const said = await within(main).findByText(OUTSIDE_SAID);
  expect(regions).toContain(said);                              // the same region: its new words are announced
  expect(said).toHaveAttribute("role", "alert");
  expect(said).toHaveClass("banner", "banner-error");
  server.on(SUMMARY, { body: SCORES });
  await getSummary("t1");
  await waitFor(() => expect(said).toBeEmptyDOMElement());
  expect(said).toBeInTheDocument();                             // emptied, not gone: ready for the next time
  expect(said).not.toHaveClass("banner");                       // and nothing shows
});
