// Phase 8, S2: the accessibility check of a drawn screen - axe-core (dev dependency, N711) over the element or the
// whole document, in jsdom. It fails on every violation it finds, naming the rule and where.
// - `html-has-lang` is off: it judges jsdom's own empty <html>; the console's index.html has lang="en"
//   (Accessible.test.jsx reads the file). Colour contrast needs a real layout: contrast.test.js checks the tokens
//   themselves, and every visual item is looked at in a browser.
// - `skip`: { "<rule id>": "<the reason - which later Phase 8 item fixes it>" }. A rule is skipped only with its
//   reason, so the list says what is still owed; it empties as the items land.
import axe from "axe-core";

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
