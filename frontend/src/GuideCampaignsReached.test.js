// Phase 8, the code re-review's C-6 (b): the administrators' guide said a department viewer is served the campaigns "in
// which one of its people was targeted" - the server serves also those in which one of them has an event and no target
// row (backend security.py `visible_campaign_filter`, N1263 - "targeted OR has an event", kept by the user; SECURITY.md
// says it so). A viewer reading the guide was not told why a campaign with no target of theirs is listed. The guide is
// read as a file.
// The re-review of 5 Dec, C56-3 (its C-3): the guide named the landing-page beacon as a source of events without a
// target - the beacon records only for a target it finds by its rid (an unknown rid waits until GoPhish reports that
// recipient); events without a target come through the events API and its CSV, which check only the campaign and the
// person. The words are held here to those code paths.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const read = (...path) => readFileSync(join(process.cwd(), "..", ...path), "utf-8");
const guide = () => read("docs", "Administration.md").replace(/\s+/g, " ");

// changed on purpose (C56-3): "(events can come without a target: imported, or from the landing-page beacon)"
test("the guide says a department viewer's campaigns are those its people were targeted in, or have an event in", () => {
  expect(guide()).toContain("only the campaigns that reached them.");
  expect(guide()).toContain("A campaign reached them when one of the department's people was targeted in it or has an event "
    + "recorded. An event can come without a target, when it was sent through the events API or imported from a CSV "
    + "(`POST /api/v1/tenants/{tid}/events`, `/events/csv`).");
  expect(guide()).not.toContain("those in which one of its people was targeted. ");
  expect(guide()).not.toContain("from the landing-page beacon)");
});

// Phase 9c (N3646, Doc-f): a local run's targets are written as it is made, but it reaches nobody before its send - both
// documents say when a viewer sees it, as the one filter of their lists has it
test("a local run is in a department viewer's lists from its send on: the guide, SECURITY.md and the filter", () => {
  const SAID = "A local run reaches them when it is sent; until then it is in none of their lists.";
  const viewers = guide().slice(guide().indexOf("A department viewer's dashboards are their department's:"));
  expect(viewers.slice(0, viewers.indexOf("### Campaign alerts"))).toContain(SAID);
  const security = read("SECURITY.md").replace(/\s+/g, " ");
  expect(security).toContain(`is left out of every list and count, as if it did not exist. ${SAID}`);
  expect(guide()).toContain("a department viewer sees it there once it was sent to someone of their department");
  const filter = body(read("backend", "app", "api", "security.py"), "visible_campaign_filter").replace(/\s+/g, " ");
  expect(filter).toContain("if dept_filter_for(user):");
  expect(filter).toContain("run.sent_at.is_(None))");
  expect(filter).toContain("~unsent.exists()]");
});

// a function of a Python file, from its `def` to the next top-level `@router`, `def` or `class`
const body = (text, name) => {
  const at = text.indexOf(`\ndef ${name}(`);
  expect(at, name).toBeGreaterThan(-1);
  const end = text.slice(at + 1).search(/\n(@router|def |class )/);
  return end < 0 ? text.slice(at) : text.slice(at, at + 1 + end);
};

test("as the code records them: the beacon only for a target, the events API and its CSV for any of the tenant's people", () => {
  // the beacon: a rid with no target waits for GoPhish (the pending queue); one with a target is recorded for it
  const beacon = body(read("backend", "app", "integrations", "beacon.py"), "ingest_beacon");
  const branch = beacon.slice(beacon.indexOf("if target is None:"));
  expect(branch).toMatch(/^if target is None:\s+_queue_pending\(db, tenant_id, batch\.rid, events, now\)\s+else:\s+events = landing_events\(db, target\.campaign_id, events\)\s+stored = /);
  expect(branch).toContain("record_landing_events(db, target, events, now)");
  // the events API and its CSV: the campaign and the person checked, no target looked for
  const routes = read("backend", "app", "api", "routes.py");
  for (const path of ['"/tenants/{tenant_id}/events"', '"/tenants/{tenant_id}/events/csv"']) {
    expect(routes).toContain(`@router.post(${path}`);
  }
  for (const name of ["ingest_events", "_ingest_csv_rows"]) {
    expect(body(routes, name)).toContain("valid_employees");
    expect(body(routes, name)).not.toContain("CampaignTarget");
  }
});
