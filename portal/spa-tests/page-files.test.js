// Phase 8, item 12 (N712): the portal page's code is plain files, loaded in the order index.html names them -
// app.js (3,992 lines) was cut at its four top-level parts and nothing else changed: the NONCE and App, then
// Emp, then Adm, then the listeners that start the page. Classic scripts share one global scope, so each later
// file sees the names of the ones before it. The harness runs exactly index.html's own list, in its order, so a
// page test runs what the browser runs.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { SCRIPTS, loadPortal, portalServer, unloadPortal, wait } from "./harness.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");
const INDEX = readFileSync(join(STATIC, "index.html"), "utf-8");
const scriptsIn = (html) => [...html.matchAll(/<script src="\/([^"]+)"><\/script>/g)].map((m) => m[1]);
const listed = scriptsIn(INDEX);
const inBody = scriptsIn(INDEX.match(/<body>([\s\S]*)<\/body>/)[1]);
const read = (name) => readFileSync(join(STATIC, name), "utf-8");

test("index.html loads the four parts in the order each one needs the ones before it", () => {
  expect(inBody).toEqual(["js/core.js", "js/employee.js", "js/admin.js", "js/start.js"]);
});

test("every script in the page's folder is loaded, each once - app.js is only the transition file", () => {
  const folder = join(STATIC, "js");
  const onDisk = existsSync(folder) ? readdirSync(folder).filter((f) => f.endsWith(".js")).map((f) => `js/${f}`) : [];
  expect([...listed].sort()).toEqual(onDisk.sort());
  expect(new Set(listed).size).toBe(listed.length);
  // the one script outside js/: item 1b's transition file for a page cached from before Phase 8 - never loaded by
  // this page (upgrade.test.js)
  expect(readdirSync(STATIC).filter((f) => f.endsWith(".js"))).toEqual(["app.js"]);
  expect(listed).not.toContain("app.js");
});

test("the page tests run exactly what the browser runs: index.html's own list, in its order", () => {
  expect(SCRIPTS).toEqual(inBody);
});

test("each part holds its own module and none of another's", () => {
  expect(inBody).toHaveLength(4);
  const [core, emp, adm, start] = inBody.map(read);
  // each part opens with its header comment (the tidy step: which part it is, what it holds), then its own code
  const code = (text) => text.slice(text.indexOf("*/") + 3);
  expect(core.startsWith("/* Awareness & Remediation Portal")).toBe(true);
  expect(core).toContain("const NONCE = ");
  expect(core).toContain("const App = (() => {");
  expect(emp.startsWith("/* ---------------- Employee ----------------")).toBe(true);
  expect(code(emp).startsWith("const Emp = (() => {")).toBe(true);
  expect(adm.startsWith("/* ---------------- Admin ----------------")).toBe(true);
  expect(code(adm).startsWith("const Adm = (() => {")).toBe(true);
  expect(start.startsWith("/* Part 4 of 4: start.js")).toBe(true);
  expect(code(start).startsWith("document.addEventListener('DOMContentLoaded', App.boot);")).toBe(true);
  expect(start).toContain("const ACTIONS = { App, Emp, Adm };");
  for (const [text, own] of [[core, "App"], [emp, "Emp"], [adm, "Adm"]]) {
    for (const other of ["App", "Emp", "Adm"].filter((m) => m !== own)) {
      expect(text).not.toContain(`const ${other} = (() => {`);
    }
  }
  expect(`${core}${emp}${adm}`).not.toContain("document.addEventListener('submit'");
});

test("loaded in that order the page starts: the start page is drawn and nothing is asked", async () => {
  vi.useFakeTimers();
  try {
    const server = portalServer();
    const page = loadPortal();
    page.App.boot();
    await wait(200);
    expect(document.querySelector("#view h1").textContent).toBe("How would you like to continue?");
    expect(server.unexpected).toEqual([]);
  } finally {
    unloadPortal();
    vi.useRealTimers();
  }
});
