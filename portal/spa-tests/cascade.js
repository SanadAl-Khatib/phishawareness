// The browser's cascade, from the portal's own style sheet, css/portal.css (Phase 7b's review fixes): of the rules that apply to an
// element - :focus and :focus-visible only while it has the (keyboard) focus, nothing hovered or pressed, no
// pseudo-element, no @media block (those are for other widths) - the most specific selector wins, then the later
// rule. jsdom draws nothing: this is what a browser would draw.
import { CSS } from "./harness.js";

// The style sheet's rules in order.
export const RULES = (() => {
  const text = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  const out = [];
  let i = 0;
  for (;;) {
    const open = text.indexOf("{", i);
    if (open < 0) return out;
    const head = text.slice(i, open).trim();
    if (head.startsWith("@")) {
      let depth = 1, j = open + 1;
      for (; depth && j < text.length; j += 1) depth += text[j] === "{" ? 1 : text[j] === "}" ? -1 : 0;
      i = j;
      continue;
    }
    const close = text.indexOf("}", open);
    const decls = {};
    for (const d of text.slice(open + 1, close).split(";")) {
      const at = d.indexOf(":");
      if (at > 0) decls[d.slice(0, at).trim()] = d.slice(at + 1).trim();
    }
    out.push({ selectors: head.split(",").map((s) => s.trim()), decls, order: out.length });
    i = close + 1;
  }
})();
const ID = /#[\w-]+/g;
const CLASSY = /\.[\w-]+|\[[^\]]*\]|:[\w-]+/g;          // classes, attributes, pseudo-classes
function specificity(selector) {
  const rest = selector.replace(ID, " ");
  return [(selector.match(ID) || []).length, (rest.match(CLASSY) || []).length,
          (rest.replace(CLASSY, " ").match(/[a-z][\w-]*/gi) || []).length];
}
const moreSpecific = (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2];
function applies(selector, el) {
  if (/::|:hover|:active/.test(selector)) return false;
  const focus = /:focus-visible|:focus/.test(selector);
  if (focus && document.activeElement !== el) return false;
  return el.matches(selector.replace(/:focus-visible|:focus/g, "") || "*");
}
// The value the cascade gives `prop` on `el`: the declarations of `prop` - and of a shorthand that sets it
// (`from`: shorthand -> its part) - of every rule that applies; null when none sets it.
export function cascade(el, prop, from = {}) {
  let best = null;
  for (const rule of RULES) {
    for (const selector of rule.selectors) {
      if (!applies(selector, el)) continue;
      for (const [name, value] of Object.entries(rule.decls)) {
        const part = name === prop ? value : from[name] ? from[name](value) : undefined;
        if (part === undefined) continue;
        const spec = specificity(selector);
        if (!best || moreSpecific(spec, best.spec) > 0 || (moreSpecific(spec, best.spec) === 0 && rule.order >= best.order)) {
          best = { spec, order: rule.order, value: part };
        }
      }
    }
  }
  return best && best.value;
}
export const ROOT = RULES.find((r) => r.selectors.includes(":root")).decls;
// The two palettes (Phase 8, item 2): the dark one is :root's tokens; the light one is :root's with the light
// block's on top - the block that applies when <html> carries data-theme="light".
export const LIGHT_BLOCK = ':root[data-theme="light"]';
const light = RULES.find((r) => r.selectors.includes(LIGHT_BLOCK));
export const PALETTES = { dark: ROOT, light: { ...ROOT, ...(light ? light.decls : {}) } };
// a colour as written (#hex, or var(--token), followed through tokens that name tokens) -> #hex, in the
// palette given (the dark one unless another is named)
export const colour = (value, palette = ROOT) => {
  let v = value;
  for (let i = 0; i < 8; i += 1) {
    const m = /^var\(--([\w-]+)\)$/.exec(v);
    if (!m) return v;
    v = palette[`--${m[1]}`];
  }
  return v;
};
const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
