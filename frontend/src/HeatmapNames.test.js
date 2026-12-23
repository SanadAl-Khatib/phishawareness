// Chat 76 (N3882): in a window of 1200 px with the menu open the heatmap wrote "Operation / s": the band's chip kept its
// place, and the name was allowed to break anywhere. The chip goes under the name now when the name's longest word does not
// fit beside it; a word breaks only when it is wider than the whole cell. Seen in Edge at 320, 360 and 540 px.
import { expect, test } from "vitest";
import { rulesFor } from "./test/css.js";

test("a department's name is not broken to make room for its band", () => {
  expect(rulesFor(".heat-top")).toMatch(/flex-wrap:\s*wrap/);
  const name = rulesFor(".heat-cell .dept");
  expect(name).toMatch(/flex:\s*1 1 min-content/);           // as wide as its longest word, then what is left of the line
  expect(name).toMatch(/min-width:\s*0/);                    // and never wider than the cell
  expect(name).toMatch(/overflow-wrap:\s*break-word/);
  expect(name).not.toMatch(/anywhere/);                      // with it, min-content is one letter
});
