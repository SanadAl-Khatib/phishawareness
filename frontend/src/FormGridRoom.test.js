// Chat 77 (N3885): with columns of 200 px the new run's form cut its tier to "Tier 3 - manager impersonati" in a window
// of 1040 px. A column has room for the longest choice of the console's forms now, and is never wider than the form.
// Measured in Edge at every width of the form from 280 to 1000 px.
import { expect, test } from "vitest";
import { rulesFor } from "./test/css.js";

test("a column of a form has room for its longest choice, and fits a narrow form", () => {
  expect(rulesFor(".form-grid")).toMatch(/grid-template-columns:\s*repeat\(auto-fill, minmax\(min\(240px, 100%\), 1fr\)\)/);
});
