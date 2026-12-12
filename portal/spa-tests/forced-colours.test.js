// Phase 8, the portal's accessibility review RP6: in forced colours (a Windows contrast theme) the theme draws every
// colour itself - each fill, each border's and outline's colour - and drops every shadow. So four states that a colour
// alone told looked alike: the theme switch on and off, the rail's marked page, a pressed tab (the sign-in's two, the
// review list's) and a focused text field. A contrast theme keeps the system colours a page names (CSS Color Adjust 1,
// section 3.1), so one block tells each state again in them, after the rules it overrides; and the QR code keeps its
// own two fills, or no camera could read it. Outside that block a focused text field's ring is transparent: unseen in
// both palettes, drawn by a contrast theme. jsdom applies no @media block: the rules are read from the sheet's text;
// the browser check confirms what a contrast theme draws.
import { CSS } from "./harness.js";

const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
const HEAD = "@media(forced-colors:active){";
function block(head) {
  const at = plain.indexOf(head);
  expect(at, head).toBeGreaterThan(-1);
  let depth = 0, i = at + head.length - 1;
  for (; i < plain.length; i += 1) {
    depth += plain[i] === "{" ? 1 : plain[i] === "}" ? -1 : 0;
    if (depth === 0) break;
  }
  return plain.slice(at + head.length, i);
}
// a text's rules as [selectors, {property: value}]
const rules = (text) => [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [
  m[1].split(",").map((s) => s.trim()),
  Object.fromEntries(m[2].split(";").filter((d) => d.includes(":")).map((d) => {
    const at = d.indexOf(":");
    return [d.slice(0, at).trim(), d.slice(at + 1).trim()];
  })),
]);
const outside = () => plain.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
// the value the forced block gives `selector`'s `property` (undefined: none)
const forced = (selector, property) => {
  const found = rules(block(HEAD)).filter(([sel]) => sel.includes(selector)).map(([, d]) => d[property]);
  return found.filter((v) => v !== undefined).pop();
};
const SYSTEM = new Set(["Canvas", "CanvasText", "LinkText", "VisitedText", "ActiveText", "ButtonFace", "ButtonText",
  "ButtonBorder", "Field", "FieldText", "Highlight", "HighlightText", "SelectedItem", "SelectedItemText", "Mark",
  "MarkText", "GrayText", "AccentColor", "AccentColorText"]);

describe("forced colours (RP6)", () => {
  test("the switch's track is filled in the system's highlight while it is on - off, it is the theme's ground", () => {
    expect(forced('button.switch[aria-checked="true"]::before', "background")).toBe("Highlight");
    expect(forced('button.switch[aria-checked="true"]::before', "border-color")).toBe("Highlight");
    expect(forced("button.switch::before", "background")).toBeUndefined();
  });

  test("the rail's marked page has a bar of its own in the highlight - a cue beyond colour, never its focus ring", () => {
    const bar = forced(".side-nav .tab.active", "border-left");
    expect(bar).toMatch(/^\d+px solid Highlight$/);
    expect(parseFloat(bar)).toBeGreaterThanOrEqual(3);
    // the bar takes its width from the padding, so the page's name does not move
    expect(parseFloat(forced(".side-nav .tab.active", "padding-left")) + parseFloat(bar)).toBe(10);
    expect(forced(".side-nav .tab.active", "outline")).toBeUndefined();      // the browser's focus ring stays free
  });

  test("a pressed tab is underlined in the highlight; the others' edge is the page's own colour, so unseen", () => {
    // a transparent edge is drawn by a contrast theme: so the tabs that are not pressed get the page's colour
    expect(forced("button.tab", "border-bottom-color")).toBe("Canvas");
    expect(forced("button.tab.active", "border-bottom-color")).toBe("Highlight");
  });

  test("the QR code keeps its own two fills", () => {
    expect(forced(".qr", "forced-color-adjust")).toBe("none");
  });

  test("every colour the block names is a system colour - a contrast theme would replace any other", () => {
    const named = rules(block(HEAD)).flatMap(([, d]) => Object.entries(d))
      .filter(([p]) => /color|background|border|outline/.test(p))
      .map(([p, v]) => [p, v.split(/\s+/).filter((w) => !/^\d|^(solid|none)$/.test(w))]);
    expect(named.length).toBeGreaterThan(0);
    for (const [p, words] of named) for (const w of words) expect(SYSTEM.has(w), `${p}: ${w}`).toBe(true);
  });

  test("the block comes after every rule it overrides, so its same selector wins", () => {
    const start = plain.indexOf(HEAD);
    const named = new Set(rules(block(HEAD)).flatMap(([sel]) => sel));
    const text = outside();
    let n = 0;
    for (const m of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const sel = m[1].split(",").map((s) => s.trim());
      if (!sel.some((s) => named.has(s))) continue;
      n += 1;
      expect(plain.indexOf(m[0].trim()), sel.join(",")).toBeLessThan(start);
    }
    expect(n).toBeGreaterThanOrEqual(4);
  });
});

// (it pinned "its ring is transparent: unseen in both palettes, drawn by a contrast theme" - RP6; since N1804 the field
// takes the page's one ring, seen in both palettes - an outline still, which a contrast theme draws in its own colour)
describe("a focused text field (RP6, N1804)", () => {
  test("its ring is the page's one outline - a contrast theme draws it; the field's own rule sets none", () => {
    const [, d] = rules(outside()).find(([sel]) => sel.includes("input:focus"));
    expect(d.outline).toBeUndefined();
    expect(d["border-color"]).toBe("var(--accent)");
    const [, ring] = rules(outside()).find(([sel]) => sel.includes(":focus-visible"));
    expect(ring.outline).toBe("2px solid var(--accent)");
  });
});
