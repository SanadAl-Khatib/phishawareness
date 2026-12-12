// Phase 8, the portal's accessibility review RP9: the rail's count of the policies to acknowledge. It was a bare number
// inside the button - a screen reader heard "Policies 2" - and folded it was clipped with the words, so a sighted
// person never saw that policies wait. Now the button is named "Policies, 2 to acknowledge" (the added words heard,
// not seen), its folded tooltip says the same, and folded a dot on its icon says that some wait: drawn by its edge, so
// a contrast theme draws it too, in the accent - at least 3 : 1 against the rail in both palettes (WCAG 1.4.11).
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";
import { PALETTES, colour, ratio } from "./cascade.js";

let server;
beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);     // the sheet's tests ask nothing
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
const said = (el) => el.textContent.replace(/\s+/g, " ").trim();
const policies = () => document.querySelector('#sideNav button[data-args=\'["policies"]\']');
async function employee(me, folded = false) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(me) });
  const page = loadPortal({ narrow: folded });      // 1080 px or narrower: folded by itself
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}

describe("the rail's count of the policies to acknowledge (RP9)", () => {
  test("the button's name says how many wait, and for what - the added words heard, not seen", async () => {
    await employee({ unacked_policies: 2 });
    expect(said(policies())).toBe("Policies, 2 to acknowledge");
    const pill = policies().querySelector(".pill");
    expect([...pill.querySelectorAll(".sr-only")].map((s) => s.textContent)).toEqual([", ", " to acknowledge"]);
    expect([...pill.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent)).toEqual(["2"]);
    expect(policies().classList.contains("counted")).toBe(true);
  });

  test("none to acknowledge: no count and no dot", async () => {
    await employee({ unacked_policies: 0 });
    expect(said(policies())).toBe("Policies");
    expect(policies().querySelector(".pill")).toBeNull();
    expect(policies().classList.contains("counted")).toBe(false);
  });

  test("folded, its tooltip is its whole name", async () => {
    await employee({ unacked_policies: 3 }, true);
    expect(document.documentElement.dataset.fold).toBe("1");
    expect(policies().title).toBe("Policies, 3 to acknowledge");
    expect(document.querySelector('#sideNav button[data-args=\'["training"]\']').title).toBe("My training");
  });
});

describe("the sheet (RP9)", () => {
  const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  const folded = (() => {
    const head = "@media(min-width:761px){";
    const at = plain.indexOf(head);
    let depth = 0, i = at + head.length - 1;
    for (; i < plain.length; i += 1) {
      depth += plain[i] === "{" ? 1 : plain[i] === "}" ? -1 : 0;
      if (depth === 0) break;
    }
    return plain.slice(at + head.length, i);
  })();
  const decls = (text, selector) => [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => m[1].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[2]).join(";");
  const DOT = 'html[data-fold="1"] .side-nav .tab.counted::after';

  test("folded, a dot on the icon says that some wait - drawn by its edge, so a contrast theme draws it too", () => {
    const dot = decls(folded, DOT);
    expect(dot).toMatch(/content:""/);
    expect(dot).toMatch(/position:absolute/);
    expect(dot).toMatch(/border:\s*\d+px solid var\(--accent\)/);
    expect(dot).toMatch(/border-radius:50%/);
    expect(dot).not.toMatch(/background/);
    expect(decls(folded, 'html[data-fold="1"] .side-nav .tab.counted')).toMatch(/position:relative/);
    // only while folded: open, the count itself is in sight
    const outside = plain.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
    expect(outside).not.toMatch(/\.counted::after/);
  });

  test("the dot stands out from the rail in both palettes (at least 3 : 1)", () => {
    for (const palette of Object.values(PALETTES)) {
      expect(ratio(colour("var(--accent)", palette), colour("var(--bg2)", palette))).toBeGreaterThanOrEqual(3);
    }
  });
});
