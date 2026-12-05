// Phase 8, the manager's N1804 (the small re-review's accessibility QUESTIONS 9; WCAG 1.4.11, 2.4.7): a focused text
// field kept its own look - its 1 px edge turned the accent and a 3 px halo came round it, its outline transparent. In
// the light palette that edge's change is 2.4 : 1 (#889598 to #0a5f67) and the halo 2.1 : 1 against the card: a 1 px
// line was the whole sign of the focus. Now a text field - an input, a select, a text area - takes the page's one ring
// as every other control does (`:focus-visible`: 2 px, solid, the accent, set 2 px off it): at least 3 : 1 against the
// card and the page in both palettes; its edge still turns the accent (a second sign); no transparent outline and no
// halo are left in its rule. A contrast theme draws the ring - an outline - in its own colour. The cascade is the
// browser's, from the page's own sheet (cascade.js - jsdom draws nothing); the browser look sees it.
import process from "node:process";
import { CSS, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";
import { PALETTES, cascade, colour } from "./cascade.js";

const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

// The page's one ring on a focused field: solid, 2 px or more, set off from it, 3 : 1 or more against the card and the
// page in both palettes - and its edge in the accent colour too.
function expectFieldRing(el) {
  el.focus();
  expect(document.activeElement).toBe(el);
  const outline = cascade(el, "outline");
  expect(outline, `the ring of ${el.outerHTML}`).toMatch(/^\d+(\.\d+)?px solid \S+$/);
  const [width, , hue] = outline.split(/\s+/);
  expect(hue, `the ring's colour on ${el.id}`).not.toBe("transparent");       // seen, not left to a contrast theme
  expect(parseFloat(width)).toBeGreaterThanOrEqual(2);
  expect(parseFloat(cascade(el, "outline-offset"))).toBeGreaterThan(0);
  for (const [name, palette] of Object.entries(PALETTES)) {
    for (const ground of ["var(--card)", "var(--bg)"]) {
      expect(ratio(colour(hue, palette), colour(ground, palette)), `${name}, against ${ground}`)
        .toBeGreaterThanOrEqual(3);
    }
  }
  expect(cascade(el, "border-color", { border: (v) => v.split(/\s+/).slice(2).join(" ") })).toBe("var(--accent)");
  expect(cascade(el, "box-shadow"), "no halo beside the ring").toBeNull();
}

const T0 = Date.parse("2026-12-05T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
async function adminOn(name) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } },
                          "GET /api/portal/admin/modules": { body: [] },
                          "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test",
                                                                      pa_tenant_id: "t1", pa_service_token_set: true,
                                                                      onboarding_floor: 30, inperson_after_days: 14 } },
                          "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  [...$("sideNav").querySelectorAll("button")].find((x) => x.textContent.trim() === name).click();
  await wait(200);
}

describe("a focused text field takes the page's one ring (N1804)", () => {
  test("the employee's sign-in: the address and the password", async () => {
    server = portalServer({ "GET /api/portal/auth/session": signedOut() });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    expectFieldRing($("le"));
    expectFieldRing($("lp"));
  });

  test("an administrator's Modules form: its text fields and its question list", async () => {
    await adminOn("Modules");
    for (const id of ["mKey", "mTitle", "mQ"]) expectFieldRing($(id));
  });

  test("Settings: the address, the tenant and a number", async () => {
    await adminOn("Settings");
    for (const id of ["sUrl", "sTid", "sFloor"]) expectFieldRing($(id));
  });

  test("the sheet: the fields' focus rule leaves the ring to the page's one rule - no transparent outline, no halo",
    () => {
      const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
      const rule = /input:focus,select:focus,textarea:focus\{([^}]*)\}/.exec(plain);
      expect(rule, "the fields' focus rule").not.toBeNull();
      expect(rule[1]).not.toMatch(/outline/);
      expect(rule[1]).not.toMatch(/box-shadow/);
      expect(rule[1]).toMatch(/border-color:var\(--accent\)/);
      expect(plain).toMatch(/(^|\})\s*:focus-visible\{outline:2px solid var\(--accent\);outline-offset:2px\}/);
    });
});
