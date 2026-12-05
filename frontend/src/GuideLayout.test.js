// Phase 8, the portal plan's item 19 for the console (N1802): the administrators' guide says how the console is laid
// out and used since Phase 8 - the side menu and its fold, the phone's Menu and drawer, the theme, Search, the notes
// that stay until dismissed, a department viewer's views (its section "The console's layout"). Each width, key, count
// and key press it gives is held here to the code that sets it: a change there fails here until the guide follows.
// The guide is read as a file, its lines joined.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { THEME_KEY } from "./theme.js";

const root = process.cwd();                                                // run from frontend/
const read = (...path) => readFileSync(join(root, ...path), "utf-8");
const guide = read("..", "docs", "Administration.md").replace(/\s+/g, " ");
const START = "## The console's layout (Phase 8)";
const layout = guide.slice(guide.indexOf(START), guide.indexOf(" ## Management"));
// the one value a pattern finds in a file - none is a failure, named by the pattern
const one = (text, pattern) => {
  const found = text.match(pattern);
  expect(found, String(pattern)).not.toBeNull();
  return found[1];
};

test("the guide has the layout's section, before Management", () => {
  expect(guide.indexOf(START)).toBeGreaterThan(-1);
  expect(guide.indexOf(START)).toBeLessThan(guide.indexOf(" ## Management"));
  expect(layout.length).toBeGreaterThan(1500);
});

test("its widths and the keys it names are the shell's and the theme's", () => {
  const shell = read("src", "shell.js");
  const rail = one(read("src", "styles.css"), /\.shell\.nav-folded \{ grid-template-columns: (\d+)px/);
  expect(layout).toContain(`folds the rail to its icons (${rail} px)`);
  expect(layout).toContain(`a window ${one(shell, /const NARROW = "\(max-width: (\d+)px\)"/)} px wide or narrower `
    + "starts folded");
  expect(layout).toContain(`kept in that browser (\`${one(shell, /const NAV_KEY = "([^"]+)"/)}\`)`);
  expect(layout).toContain(`a window ${one(shell, /const PHONE = "\(max-width: (\d+)px\)"/)} px wide or narrower`);
  expect(layout).toContain(`kept in that browser (\`${THEME_KEY}\`)`);
});

test("its notes are the toasts: three kinds, three at most, F8", () => {
  const notify = read("src", "notify.js");
  for (const words of ["Filters cleared.", "Selection cleared."]) {
    expect(notify).toContain(`say("${words}", undo)`);                  // the toast itself, not the file's comment
    expect(layout).toContain(`"${words}"`);
  }
  expect(notify).toContain("`Exported ${n} selected ${n === 1 ? \"person\" : \"people\"}.`");
  expect(layout).toContain("\"Exported 3 selected people.\"");
  const toasts = read("src", "components", "Toasts.jsx");
  const most = { 3: "three" }[one(toasts, /\nconst MOST = (\d+);/)];
  expect(layout).toContain(`At most ${most} are shown`);
  expect(toasts).toContain('e.key !== "F8"');
  expect(layout).toContain("F8 takes the focus to the Undo shown, else to the newest note's Dismiss");
});

test("its Search is the palette: Ctrl+K - Cmd+K on a Mac -, its ways out, no campaigns for a department viewer", () => {
  expect(read("src", "App.jsx")).toContain('aria-keyshortcuts="Control+K Meta+K"');
  const palette = read("src", "components", "CommandPalette.jsx");
  expect(palette).toContain("closeOutside");
  expect(palette).toContain(">Close</button>");
  expect(palette).toContain('tenantId && canManage && { key: "campaigns"');
  expect(layout).toContain("Ctrl+K (Cmd+K on a Mac)");
  expect(layout).toContain("Escape, **Close**, Ctrl+K again or a tap outside it closes it");
  expect(layout).toContain("a department viewer is offered pages and people only");
});
