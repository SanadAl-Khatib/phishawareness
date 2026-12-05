// Phase 8, the small re-review's A56-4 (the accessibility review's A-4, LOW): B4-5 put Close beside the command
// palette's field, in one row that never wraps - at 320-375 px the field kept about 160-215 px, and its placeholder
// (its only visible words, and since A-5 its name: "Search pages, people and campaigns" for an administrator, "Search
// pages, organisations, people and campaigns" for a super administrator) was cut - the eye lost what it searches. On a
// phone (480 px wide or less) the field has a line of its own and Close goes under it, at the right. jsdom has no
// layout: the sheet's rules are read (as reflow.test.js reads them).
import { describe, expect, test } from "vitest";
import { css, declsOf, media, mediaAt } from "./test/css.js";

const PHONE = "(max-width: 480px)";
const phone = (selector) => declsOf(media(PHONE), selector);

describe("the palette's field keeps its words whole on a phone (A56-4)", () => {
  test("480 px or narrower: the head wraps, the field takes the whole line, Close goes under it at the right", () => {
    expect(phone(".palette-head")).toMatch(/flex-wrap:\s*wrap/);
    expect(phone(".palette-head .palette-field")).toMatch(/flex-basis:\s*100%/);
    expect(phone(".palette-close")).toMatch(/margin-left:\s*auto/);
  });

  test("... after the row's own rules, which it changes", () => {
    const [at] = mediaAt(PHONE);
    expect(at).toBeGreaterThan(css.indexOf(".palette-head .palette-field {"));
  });
});
