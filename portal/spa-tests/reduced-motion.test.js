// Phase 8, the portal's accessibility review RP7: "reduce motion" stops every movement the style sheet makes. The
// block said `.rail{transition:none}`, which lost to `.shell.drawer-open .rail{...transition:transform .2s ease}` on
// specificity, so the drawer still slid in for 200 ms. Now every rule whose transition moves something (a transform)
// has its own `transition:none` there - the same selector, so it wins, the block coming after it. A colour fading
// (the buttons) is not motion and stays. jsdom applies no @media block: the rules are read from the sheet's text.
import { CSS } from "./harness.js";

const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
const HEAD = "@media(prefers-reduced-motion:reduce){";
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
const rules = (text) => [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [m[1].split(",").map((s) => s.trim()), m[2]]);
// every rule of the sheet, @media blocks opened (a rule's text, its selectors and where it starts)
const everywhere = () => [...plain.replace(/@media[^{]*\{/g, " ").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map((m) => ({ sel: m[1].split(",").map((s) => s.trim()), decls: m[2], at: plain.indexOf(`{${m[2]}}`) }));

describe("reduce motion (RP7)", () => {
  test("every rule whose transition moves something has its own transition:none under reduce motion", () => {
    const reduced = rules(block(HEAD));
    const stopped = new Set(reduced.filter(([, d]) => /transition:\s*none/.test(d)).flatMap(([sel]) => sel));
    const moving = everywhere().filter((r) => /transition:[^;]*transform/.test(r.decls)).flatMap((r) => r.sel);
    expect(moving).toEqual(expect.arrayContaining([".rail", ".shell.drawer-open .rail"]));
    expect(moving.filter((s) => !stopped.has(s))).toEqual([]);
  });

  test("the block comes after the rules it stops, so the same selector wins", () => {
    const start = plain.indexOf(HEAD);
    const moving = everywhere().filter((r) => /transition:[^;]*transform/.test(r.decls) && !r.decls.includes("none"));
    expect(moving.length).toBeGreaterThan(0);
    for (const r of moving) expect(r.at, r.sel.join(",")).toBeLessThan(start);
  });

  test("a colour fading is not motion: the buttons keep theirs", () => {
    const button = rules(plain).find(([sel]) => sel.includes("button") && sel.includes(".btn"));
    expect(button[1]).toMatch(/transition:background-color \.15s ease,border-color \.15s ease/);
    expect(rules(block(HEAD)).flatMap(([sel]) => sel)).not.toContain("button");
  });
});
