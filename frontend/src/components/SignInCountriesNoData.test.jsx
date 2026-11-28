// The setting page's no-data line says what a SAVED Alert or Block does then
// (Phase 7b, review FX34 - the console's no-data line, N504; N184). With no
// country data the check is skipped for every organisation - sign-ins go on
// as with Off -, but the red line only said that Alert and Block "cannot be
// saved": an administrator whose Block was saved before could take it to be
// working. Now it says that the saved one checks nothing until data comes.
// The line follows the setting as saved, not the choice being made in the
// form. Only fetch is replaced.
import { within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { ALERT_JO, PAGE, page, paragraph, section, setting } from "../test/signInCountries.jsx";

const NO_DATA = { data: { has_data: false, date: null, is_old: false },
                  your_address: { country: null, name: null, second: null, second_name: null } };
const CANNOT = "This server has no country data yet, so Alert and Block cannot be saved: they would check nothing.";
const savedChecksNothing = (mode) => `This server has no country data yet, so the saved ${mode} checks nothing until `
  + "it has some: sign-ins go on as with Off. Alert and Block cannot be saved until then.";

describe("no country data (FX34, N184)", () => {
  test.each([["alert", "Alert"], ["block", "Block"]])(
    "with %s saved, the red line says it checks nothing until data comes", async (mode, label) => {
      page({ [PAGE]: { body: { ...ALERT_JO, mode, ...NO_DATA } } });
      const sec = await section();
      const red = paragraph(sec, savedChecksNothing(label));
      expect(red).not.toBeNull();
      expect(red).toHaveClass("banner", "banner-error");
      expect(paragraph(sec, CANNOT)).toBeNull();
      expect(within(sec).queryByText(/Country data: the internet/)).toBeNull();
    });

  test("with Off saved, it says only that Alert and Block cannot be saved - whatever the form's choice", async () => {
    const { user } = page({ [PAGE]: { body: setting(NO_DATA) } });
    const sec = await section();
    expect(paragraph(sec, CANNOT)).toHaveClass("banner", "banner-error");
    await user.click(within(sec).getByRole("radio", { name: /^Block/ }));       // not saved: no change
    expect(paragraph(sec, CANNOT)).not.toBeNull();
    expect(within(sec).queryByText(/checks nothing until/)).toBeNull();
  });

  test("a saved Block whose form now shows Off is still said as the saved Block", async () => {
    const { user } = page({ [PAGE]: { body: { ...ALERT_JO, mode: "block", ...NO_DATA } } });
    const sec = await section();
    await user.click(within(sec).getByRole("radio", { name: /^Off/ }));
    expect(paragraph(sec, savedChecksNothing("Block"))).not.toBeNull();
  });
});
