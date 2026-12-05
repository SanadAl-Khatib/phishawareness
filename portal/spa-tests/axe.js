// Phase 8, the portal plan's item 15: the accessibility check of a drawn screen - axe-core over the whole page, in
// jsdom. It fails on every violation it finds, naming the rule and where. axe-core is the console's dev dependency
// (N711): the portal has no node_modules of its own, so it is required from frontend/, where the page tests run.
// - `html-has-lang` is off: the harness puts index.html's head and body into jsdom's own <html>, which has no lang;
//   the page file's `<html lang="en">` is read by accessible-screens.test.js itself.
// - What a green run here does NOT cover: jsdom draws nothing, and axe's "incomplete" answers are not read - so colour
//   contrast (`color-contrast`), a target's size (`target-size`) and whether a box that scrolls can be reached from
//   the keyboard (`scrollable-region-focusable`) can never fail in these tests. palettes.test.js checks the colours
//   themselves, and every visual item is looked at in a browser.
// - The check runs on real timers (axe waits on its own): call it once the screen is drawn. A test on fake timers
//   gets its clock back at the time it had (not the wall clock's - the code review's C-5); but the fake clock is
//   made anew, so the page's timers set before the check are DROPPED, never run: a test does not wait, across a
//   check, for a timer set before it (the session's next check, a message's 100 ms, "Still there?").
import { createRequire } from "node:module";
import { join } from "node:path";
import process from "node:process";

const axe = createRequire(join(process.cwd(), "package.json"))("axe-core");      // run from frontend/
// Off: `html-has-lang` (above), and the two colour rules (the plan's item 15: "colour rules off") - jsdom draws
// nothing, so `color-contrast` and `link-in-text-block` could only answer "incomplete": palettes.test.js checks the
// palettes' contrast, the links' underline is a rule of the sheet. (jsdom still prints "Not implemented:
// HTMLCanvasElement's getContext()" on a few screens: axe measures a text against an icon font's ligatures with a
// canvas jsdom does not have - that measure is left out, as every visual one is here.)
const OFF = { "html-has-lang": { enabled: false }, "color-contrast": { enabled: false },
              "link-in-text-block": { enabled: false } };

export async function expectAccessible(where = document) {
  const fake = vi.isFakeTimers(), now = Date.now();
  if (fake) vi.useRealTimers();
  try {
    const { violations } = await axe.run(where, { rules: OFF, resultTypes: ["violations"] });
    if (violations.length) {
      const found = violations.map((v) => `${v.id} (${v.impact}): ${v.help} - at ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
      throw new Error(`axe found ${violations.length}:\n${found.join("\n")}`);
    }
  } finally {
    if (fake) { vi.useFakeTimers(); vi.setSystemTime(now); }
  }
}
