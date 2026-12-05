// Phase 8, S2: the accessibility check of a drawn screen - axe-core (dev dependency, N711) over the element or the
// whole document, in jsdom. It fails on every violation it finds, naming the rule and where.
// - `html-has-lang` is off: it judges jsdom's own empty <html>; the console's index.html has lang="en"
//   (Accessible.test.jsx reads the file).
// - What a green run here does NOT cover (RA16 (d)): jsdom draws nothing, and axe's "incomplete" answers are not
//   read - so colour contrast (`color-contrast`), a target's size (`target-size`) and whether a box that scrolls can
//   be reached from the keyboard (`scrollable-region-focusable`) can never fail in these tests. contrast.test.js
//   checks the colours themselves, and every visual item is looked at in a browser.
// - `skip`: { "<rule id>": "<the reason - which later Phase 8 item fixes it>" }. A rule is skipped only with its
//   reason, so the list says what is still owed; it empties as the items land.
import axe from "axe-core";

// How long a test of the two axe files may take (C56-5, the manager's message of 5 Dec): each draws the console and runs
// axe over the whole page - about a second each here, but the baseline of 5 Dec, the machine under a full load, took
// two of them past Vitest's 5 s. Given per file, to each `describe` of AxeEveryScreen.test.jsx and AxeFilled.test.jsx -
// never to the whole suite - with the figure the console's other long tests take one by one (Account.test.jsx, 20 s).
export const AXE_TEST_MS = 20_000;

const NOT_THE_PAGE_FILE = { "html-has-lang": { enabled: false } };

export async function expectAccessible(where, { skip = {} } = {}) {
  const rules = { ...NOT_THE_PAGE_FILE };
  for (const [id, reason] of Object.entries(skip)) {
    if (typeof reason !== "string" || !reason.trim()) throw new Error(`axe rule ${id} is skipped without a reason`);
    rules[id] = { enabled: false };
  }
  const { violations } = await axe.run(where, { rules, resultTypes: ["violations"] });
  if (violations.length) {
    const found = violations.map((v) => `${v.id} (${v.impact}): ${v.help} - at ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
    throw new Error(`axe found ${violations.length}:\n${found.join("\n")}`);
  }
}
