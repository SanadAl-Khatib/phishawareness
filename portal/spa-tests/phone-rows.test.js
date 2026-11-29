// Phase 8, B2-2 (the second browser look): the shell is at least as tall as the screen, and on a phone (760 px or
// narrower) it is one column - the header, which holds the phone bar (the drawer is fixed, out of the flow), and the
// main part. A grid gives its free height to the rows that do not say how tall they are: both rows were stretched,
// so on the start page the header was 222 px around a 57 px bar, the gap changed from page to page, and the page
// moved up as its content came (a layout shift at load). B2-2 sized the rows; since RP12 the phone's shell is a
// column of blocks (the header sticks - phone-bar-stays.test.js): the header as tall as its bar, the page right
// under it, the free height below the page. jsdom has no layout: this reads the style sheet the browser draws from.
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

test("on a phone its header is as tall as the bar it holds - a column of blocks, never a grid's stretched rows", () => {
  const phone = rule(".shell", "max-width:760px");
  // since RP12 blocks, not two grid rows: a block is as tall as its content, never stretched by the screen's
  // height - and the header, whose containing block is then the whole shell, can stick (phone-bar-stays.test.js)
  expect(phone.display).toBe("block");
  expect(phone["grid-template-rows"]).toBeUndefined();
});
