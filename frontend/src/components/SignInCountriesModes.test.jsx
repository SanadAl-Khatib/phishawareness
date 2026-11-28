// The Off / Alert / Block cards look as the Scoring model's cards (Phase 7b,
// review FX31 - the browser check's BD1). They sat in `<fieldset
// className="field">`, so the console's `.field label` and `.field input`
// rules (styles.css) took them over: each card a block instead of a row, its
// title and description in capitals with letter-spacing, and the radio
// stretched to the card's width - its keyboard focus a thin strip across the
// card. They are a group of choices, not a field: the Scoring model's cards
// just above get exactly the same rules. Read with the real styles.css in
// jsdom, whose getComputedStyle weighs selectors by specificity as browsers
// do. Only fetch is replaced.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { ALERT_JO, PAGE, page, section } from "../test/signInCountries.jsx";

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");   // run from frontend/
let sheet;
beforeEach(() => {
  sheet = document.createElement("style");
  sheet.textContent = css;
  document.head.append(sheet);
});
afterEach(() => sheet.remove());

const look = (el, props) => {
  const style = getComputedStyle(el);
  return Object.fromEntries(props.map((p) => [p, style.getPropertyValue(p)]));
};
const CARD = ["display", "align-items", "gap", "padding-top", "padding-left", "border-top-width", "border-top-style",
  "border-top-color", "border-radius", "background-color", "box-shadow", "cursor", "text-transform", "letter-spacing",
  "font-size", "font-weight", "color", "margin-bottom"];
const RADIO = ["width", "margin-top", "flex-grow", "flex-shrink"];
const WORDS = ["display", "text-transform", "letter-spacing", "font-size", "font-weight", "color", "margin-top",
  "margin-bottom"];
const GROUP = ["border-top-width", "border-top-style", "padding-top", "padding-left", "margin-left", "margin-bottom",
  "min-width"];
const LEGEND = ["font-size", "color", "text-transform", "letter-spacing", "margin-bottom", "padding-left"];

// a card - the label that holds the radio - of each section
const card = (scope, name) => within(scope).getByRole("radio", { name: new RegExp(`^${name}`) }).closest("label");
async function bothSections(routes = {}) {
  page(routes);
  const countries = await section();
  await screen.findByRole("heading", { name: "Scoring model" });
  const scoring = screen.getByRole("heading", { name: "Scoring model" }).closest(".panel");
  return { countries, scoring };
}

describe("the mode cards (FX31)", () => {
  test.each([
    ["the chosen card", "Off", "Blend"],
    ["a card not chosen", "Alert", "Peak"],
  ])("%s looks as the Scoring model's: a row, the radio its own size, the words in their own case",
    async (_, mine, theirs) => {
      const { countries, scoring } = await bothSections();
      const [a, b] = [card(countries, mine), card(scoring, theirs)];
      expect(a.className).toBe(b.className);                     // set-mode, and "sel" on the chosen one
      expect(look(a, CARD)).toEqual(look(b, CARD));
      expect(look(a, CARD).display).toBe("flex");
      expect(look(a, CARD)["text-transform"]).not.toBe("uppercase");
      const [ra, rb] = [within(a).getByRole("radio"), within(b).getByRole("radio")];
      expect(look(ra, RADIO)).toEqual(look(rb, RADIO));
      expect(look(ra, RADIO).width).not.toBe("100%");
      for (const part of [".set-mode-label", ".set-mode-desc"]) {
        expect(look(a.querySelector(part), WORDS)).toEqual(look(b.querySelector(part), WORDS));
      }
    });

  test("they stay one group named by its legend, with no frame - the legend reads as the form's other ones",
    async () => {
      const { countries } = await bothSections({ [PAGE]: { body: ALERT_JO } });
      const group = within(countries).getByRole("group",
        { name: "When a sign-in comes from outside the trusted countries" });
      expect(within(group).getAllByRole("radio").map((r) => r.value)).toEqual(["off", "alert", "block"]);
      // the picker's group just below it (Alert): a field's group of choices, as the form draws them
      const picker = within(countries).getByRole("group", { name: "The trusted countries (1 to 30)" });
      expect(look(group, GROUP)).toEqual(look(picker, GROUP));
      expect(look(group.querySelector("legend"), LEGEND)).toEqual(look(picker.querySelector("legend"), LEGEND));
    });
});
