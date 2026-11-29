// Phase 8, B2-2 (the second browser look): the shell is at least as tall as the screen, and on a phone (760 px or
// narrower) it is one column of two rows - the header, which holds the phone bar (the drawer is fixed, out of the
// flow), and the main part. A grid gives its free height to the rows that do not say how tall they are: both rows
// were stretched, so on the start page the header was 222 px around a 57 px bar, the gap changed from page to page,
// and the page moved up as its content came (a layout shift at load). Now the header row is as tall as its bar and
// the main part takes the rest. jsdom has no layout: this reads the style sheet the browser draws from.
import { CSS } from "./harness.js";

// a rule's declarations inside the @media block `media` (null: outside every block), as {property: value}
function rule(selector, media = null) {
  const text = media === null ? CSS.replace(/@media[^{]*\{(?:[^{}]*\{[^}]*\})*[^{}]*\}/g, "")
    : CSS.match(new RegExp(`@media\\(${media.replace(/[()]/g, "\\$&")}\\)\\{([\\s\\S]*?)\\n\\}`))[1];
  const found = text.match(new RegExp(`(^|\\n) *${selector.replace(/[.*]/g, "\\$&")}\\{([^}]*)\\}`));
  if (!found) return null;
  return Object.fromEntries(found[2].split(";").filter(Boolean).map((d) => {
    const at = d.indexOf(":");
    return [d.slice(0, at).trim(), d.slice(at + 1).trim()];
  }));
}

test("the shell is at least as tall as the screen, beside the rail at every wider width", () => {
  const shell = rule(".shell");
  expect(shell["min-height"]).toBe("100vh");
  expect(shell["grid-template-columns"]).toBe("236px minmax(0,1fr)");     // one row: the rail and the page
  expect(shell["grid-template-rows"]).toBeUndefined();
});

test("on a phone its header row is as tall as the bar it holds, and the main part takes the free height", () => {
  const phone = rule(".shell", "max-width:760px");
  expect(phone["grid-template-columns"]).toBe("minmax(0,1fr)");           // one column: the header above the page
  // two rows, the header's as tall as its content - never stretched by the screen's height - the page's the rest
  expect(phone["grid-template-rows"]).toBe("auto 1fr");
});
