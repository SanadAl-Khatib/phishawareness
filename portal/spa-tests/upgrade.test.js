// Phase 8, item 1b (B1-1): /app.js is a transition file, not one of the page's scripts. A browser that kept the
// page from before Phase 8 (its files had no Cache-Control) runs the OLD index.html, which asks for /app.js: that
// file now reloads the page once - a reload revalidates the document and brings the new index.html, which never
// asks for /app.js. A mark in the tab's sessionStorage makes sure it reloads at most once, even if an old copy
// came back (N775). Here the script runs against an old-style document with a stand-in for `location`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

const SOURCE = readFileSync(join(process.cwd(), "..", "portal", "app", "static", "app.js"), "utf-8");
const OLD_PAGE = '<div class="topbar"><div class="brand"><span>Awareness &amp; Remediation Portal</span></div></div>'
  + '<div id="view" class="wrap"></div>';
function run() {
  const location = { reload: vi.fn() };
  new Function("location", SOURCE)(location);
  return location.reload;
}

beforeEach(() => {
  document.body.innerHTML = OLD_PAGE;
  sessionStorage.clear();
});
afterEach(() => {
  document.body.innerHTML = "";
  sessionStorage.clear();
});

test("an old page that runs it is reloaded once - the reload brings the new page", () => {
  expect(run()).toHaveBeenCalledTimes(1);
  expect(sessionStorage.getItem("portal_upgrade_reloaded")).toBe("1");
});

test("never twice in one tab: an old page served again is not reloaded again - no loop", () => {
  expect(run()).toHaveBeenCalledTimes(1);
  expect(run()).not.toHaveBeenCalled();
});

test("a kept mark of another shape counts as none: reloaded, and the mark set right", () => {
  sessionStorage.setItem("portal_upgrade_reloaded", "yes");
  expect(run()).toHaveBeenCalledTimes(1);
  expect(sessionStorage.getItem("portal_upgrade_reloaded")).toBe("1");
});

test("a browser that keeps nothing: one reload all the same", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
  expect(run()).toHaveBeenCalledTimes(1);
});

test("it does nothing else: no request, no markup, no other storage - and the old page is left as it is", () => {
  expect(SOURCE).not.toMatch(/fetch|XMLHttpRequest|innerHTML|localStorage|document\.|cookie/);
  run();
  expect(document.body.innerHTML).toBe(OLD_PAGE);
});
