// Phase 8's fix round, A-8: in a Windows contrast theme (forced colours) the browser drops every background - the
// loading shapes of People, the Overview and Trends (drawn by a background only) disappeared, and with them every
// sign that something is being read (their words are a screen reader's). They are drawn in a system colour, the
// reviewer's GrayText, in a forced-colours block AFTER their own rules (a media query adds no weight: A-4's way).
// jsdom has no forced colours: the rules are read, as forcedColors.test.js reads its own.
import { expect, test } from "vitest";
import { css, declsOf, media, mediaAt } from "./test/css.js";

test.each([".skeleton-bar", ".skeleton-tile", ".skeleton-block"])(
  "%s is drawn in a system colour in a contrast theme - after its own rule (A-8)", (selector) => {
    expect(declsOf(media("(forced-colors: active)"), selector)).toMatch(/(?:^|[;\s])background:\s*GrayText;/);
    const base = css.indexOf(`${selector} {`);                                   // its own rule
    const forced = css.lastIndexOf(selector);                                     // ... then the contrast theme's
    expect(base).toBeGreaterThan(-1);
    expect(forced).toBeGreaterThan(base);
    expect(mediaAt("(forced-colors: active)").some((at) => at > base && at < forced)).toBe(true);
  });
