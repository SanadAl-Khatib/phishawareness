// Phase 8, R1a: the console's address - `#/<view>` and that view's settings - read and written in route.js alone,
// each value checked against what the view knows (his route.js took any section and any value). The views are the
// seven of App.jsx's PAGES, To review and Account too (the manager's N714, G8); a super administrator's organisation
// is its id; never an account link's token, a name, an email or People's search text (N714, G9).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";
import { readRoute, routeHash } from "./route.js";

const ID = "3f9c2e1a-7b4d-4c8e-9a1f-2b3c4d5e6f70";

describe("reading an address", () => {
  test.each(["overview", "people", "trends", "calculation", "simulations", "manage", "organisations", "aiprovider",
    "review", "account"])("#/%s is that view",
    (view) => {
      expect(readRoute(`#/${view}`)).toEqual({ view, org: null, settings: {} });
    });

  test("an unknown view - or none after #/ - is the Overview", () => {
    for (const hash of ["#/", "#/nowhere", "#/People", "#/people/e1", "#/../account"]) {
      expect(readRoute(hash)?.view, hash).toBe("overview");
    }
  });

  test("no route: an empty address, a bare #, and an account link's #link= (link.js reads that first)", () => {
    for (const hash of ["", "#", "#link=violet-harbor-ceramic-47", "#main-content", "people", null, undefined, 7]) {
      expect(readRoute(hash), String(hash)).toBeNull();
    }
  });

  test("People's settings it knows are kept: a department, a band, a seniority, the sort and its direction", () => {
    expect(readRoute("#/people?dept=Finance&band=High&role=Manager&sort=name&dir=asc")).toEqual({
      view: "people", org: null,
      settings: { dept: "Finance", band: "High", role: "Manager", sort: "name", dir: "asc" } });
    expect(readRoute("#/people?dept=Sales%20%26%20Marketing").settings).toEqual({ dept: "Sales & Marketing" });
  });

  test("a value the view does not know is dropped - the others stay", () => {
    expect(readRoute("#/people?band=Severe&sort=salary&dir=up&role=Manager").settings).toEqual({ role: "Manager" });
    expect(readRoute("#/trends?weeks=8").settings).toEqual({ weeks: "8" });
    expect(readRoute("#/trends?weeks=9").settings).toEqual({});
    expect(readRoute("#/manage?tab=users").settings).toEqual({ tab: "users" });
    expect(readRoute("#/manage?tab=secrets").settings).toEqual({});
  });

  test("a setting of another view is dropped", () => {
    expect(readRoute("#/trends?tab=users&band=High").settings).toEqual({});
    expect(readRoute("#/overview?weeks=26").settings).toEqual({});
  });

  test("the calculation's person is an id, as an organisation is - anything else is dropped (Phase 9c, S4)", () => {
    expect(readRoute(`#/calculation?person=${ID}`)).toEqual({ view: "calculation", org: null,
                                                               settings: { person: ID } });
    for (const bad of ["ana%40example.test", "a%20b", "x".repeat(65), ""]) {
      expect(readRoute(`#/calculation?person=${bad}`).settings, bad).toEqual({});
    }
    expect(readRoute(`#/people?person=${ID}`).settings).toEqual({});
    expect(routeHash({ view: "calculation", settings: { person: ID } })).toBe(`#/calculation?person=${ID}`);
  });

  test("never read: People's search text, a value with an @, a control character, a value too long", () => {
    expect(readRoute("#/people?q=ana").settings).toEqual({});
    expect(readRoute("#/people?dept=ana%40example.test").settings).toEqual({});
    expect(readRoute("#/people?dept=Fin%0Aance").settings).toEqual({});
    expect(readRoute(`#/people?dept=${"a".repeat(81)}`).settings).toEqual({});
    expect(readRoute(`#/people?dept=${"a".repeat(80)}`).settings).toEqual({ dept: "a".repeat(80) });
  });

  test("an organisation is an id - anything else is dropped", () => {
    expect(readRoute(`#/people?org=${ID}`).org).toBe(ID);
    expect(readRoute("#/people?org=o1").org).toBe("o1");
    for (const bad of ["", "a b", "<script>", "o1;drop", "x".repeat(65), "ana%40example.test"]) {
      expect(readRoute(`#/people?org=${bad}`).org, bad).toBeNull();
    }
  });

  test("a second ? is part of the settings, never of the view", () => {
    expect(readRoute("#/trends?weeks=12?x=1")).toEqual({ view: "trends", org: null, settings: {} });
    expect(readRoute("#/trends?x=1&weeks=12")).toEqual({ view: "trends", org: null, settings: { weeks: "12" } });
  });
});

describe("writing an address", () => {
  test("a view and its settings, in a fixed order; an organisation first", () => {
    expect(routeHash({ view: "people" })).toBe("#/people");
    expect(routeHash({ view: "people", org: ID, settings: { sort: "name", dir: "asc", band: "High" } }))
      .toBe(`#/people?org=${ID}&band=High&sort=name&dir=asc`);
    expect(routeHash({ view: "manage", settings: { tab: "integration" } })).toBe("#/manage?tab=integration");
    expect(routeHash({ view: "trends", settings: { weeks: "26" } })).toBe("#/trends?weeks=26");
  });

  test("what it writes reads back as it was", () => {
    const route = { view: "people", org: "o1", settings: { dept: "Sales & Marketing", role: "Staff", dir: "desc" } };
    expect(readRoute(routeHash(route))).toEqual(route);
  });

  test("never written: a setting the view does not know, a value it does not know, an empty one", () => {
    expect(routeHash({ view: "trends", settings: { weeks: "9", tab: "users" } })).toBe("#/trends");
    expect(routeHash({ view: "people", settings: { band: "", sort: "salary" } })).toBe("#/people");
    expect(routeHash({ view: "nowhere" })).toBe("#/overview");
  });

  test("never written: People's search text, an email, an organisation that is not an id", () => {
    expect(routeHash({ view: "people", settings: { q: "ana", dept: "ana@example.test" } })).toBe("#/people");
    expect(routeHash({ view: "overview", org: "Contoso Ltd" })).toBe("#/overview");
    expect(routeHash({ view: "overview", org: "ana@example.test" })).toBe("#/overview");
  });
});

// R1d: the administrators' guide says what an address keeps - and what it never holds
test("the guide says what the console's addresses keep, and never hold", () => {
  const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
  expect(doc).toContain("### The console's addresses");
  expect(doc).toContain("People's department, band and role filters and its sort, the Trends range, the Manage tab");
  expect(doc).toContain("It never holds a name, an email or People's search text.");
  expect(doc).toContain("A changed filter, range or tab replaces the entry; it adds none.");
});
