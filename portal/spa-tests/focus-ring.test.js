// FX36 (Phase 7b's a11y review A1, N453 - WCAG 2.4.7, 1.4.11): every radio and box on the portal's page shows
// where the keyboard focus is. `input:focus{outline:none;border-color:...}` took the browser's own ring away from
// every input - and a border colour draws nothing on a native radio or box (the browser paints those itself): the
// "Allow until" choices (the dialog's first focus), the picker's boxes, the quiz's answers and the Settings boxes
// showed no focus at all. Now they have a ring of their own, as the console's (`frontend/src/styles.css`, its
// `:focus-visible` rule); the text fields - which kept their look (no ring, their border in the accent colour) -
// take the page's one ring too since N1804, their border still in the accent colour (field-focus-ring.test.js).
//
// The cascade is the browser's: of the rules of the page's style sheet that apply to the focused element (by keyboard, nothing
// hovered), the most specific selector wins, then the later rule - computed here for the real page's own fields
// (jsdom draws nothing).
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait, buttonsIn } from "./harness.js";
import { PALETTES, colour } from "./cascade.js";

// The style sheet's rules in order - an @media block's are for other widths and left out.
const RULES = (() => {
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
// Does `selector` apply to `el` while it has the keyboard focus (nothing hovered or pressed)?
function applies(selector, el) {
  if (/::|:hover|:active/.test(selector)) return false;
  return el.matches(selector.replace(/:focus-visible|:focus/g, "") || "*");
}
// The value the cascade gives `prop` on the focused `el`: the declarations of `prop` - and of a shorthand that
// sets it (`from`: shorthand -> its part) - of every rule that applies; null when none sets it.
function cascade(el, prop, from = {}) {
  expect(document.activeElement).toBe(el);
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
// the colours: tokens followed to their hex in each palette (Phase 8, item 2 - cascade.js's)
const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

// A ring that shows: solid, at least 2 px, told from the card it sits on (1.4.11: 3:1), around the control.
function expectRing(el) {
  el.focus();
  const outline = cascade(el, "outline");
  expect(outline, `the ring of ${el.outerHTML}`).toMatch(/^\d+(\.\d+)?px solid \S+$/);
  const [width, , hue] = outline.split(/\s+/);
  expect(parseFloat(width)).toBeGreaterThanOrEqual(2);
  for (const palette of Object.values(PALETTES)) {                   // both palettes (Phase 8, item 2)
    expect(ratio(colour(hue, palette), colour("var(--card)", palette))).toBeGreaterThanOrEqual(3);
  }
  expect(parseFloat(cascade(el, "outline-offset"))).toBeGreaterThan(0);
}
// A text field's look (N1804 - it was "no ring to be seen", its outline transparent): the page's one ring, as every
// other control, and its border in the accent colour too.
function expectFieldLook(el) {
  expectRing(el);
  expect(cascade(el, "border-color", { border: (v) => v.split(/\s+/).slice(2).join(" ") })).toBe("var(--accent)");
}

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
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
async function tap(label, root = $("view")) {
  const b = buttonsIn(root).find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function adminPage(routes) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
function choose(value) {
  const radio = document.querySelector(`input[name="allow-scope"][value="${value}"]`);
  radio.click();
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}

describe("a radio or a box with the keyboard focus shows a ring (FX36, A1); a text field the page's one ring too "
  + "(N1804)", () => {
  test("Allow until: the choices - the dialog's first focus -, the picker's boxes; its fields ringed too (N1804)",
    async () => {
    await adminPage({ "GET /api/portal/admin/activity": { body: [] },
                      "GET /api/portal/admin/activity/review": { body: { entries: [ANN] } } });
    await tap("Activity");
    await tap("Allow until");
    const radios = [...document.querySelectorAll('input[name="allow-scope"]')];
    expect(document.activeElement).toBe(radios[0]);              // where the dialog puts the focus
    for (const radio of radios) expectRing(radio);
    expectFieldLook($("allow-date"));
    expectFieldLook($("allow-note"));
    choose("chosen");
    expectRing(document.querySelector('#allow-listed input[name="allow-country"]'));
    const find = $("allow-find");
    expectFieldLook(find);
    find.value = "canad";
    find.dispatchEvent(new Event("input", { bubbles: true }));
    expectRing(document.querySelector('#allow-matches input[name="allow-country"]'));
    choose("any");
    expectFieldLook($("allow-code"));
  });

  test("the quiz's answers - an older radio of the page", async () => {
    const assignment = { id: "a1", status: "assigned", reason: "manual", best_score: 0,
                         module: { title: "Spotting phishing", kind: "remediation", level: 1, description: "" } };
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/assignments": { body: [assignment] },
                            "GET /api/portal/assignments/a1": { body: {
                              module: { title: "Spotting phishing", kind: "remediation", level: 1, lesson_html: "",
                                        min_seconds: 60 },
                              unlocked: true, watched_seconds: 60,
                              questions: [{ text: "Which link is safe?", choices: ["A", "B"] }] } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await tap("Start");
    const answers = [...document.querySelectorAll('#exam input[type="radio"]')];
    expect(answers).toHaveLength(2);
    for (const answer of answers) expectRing(answer);
  });

  test("the Settings boxes - Ticketing and publishing a policy; their fields ringed too (N1804)", async () => {
    await adminPage({
      "GET /api/portal/admin/ticket-config": { body: { enabled: false, webhook_url: "", auth_header_name: "",
                                                        auth_header_set: false, system_label: "Jira" } },
      "GET /api/portal/admin/tickets": { body: [] },
      "GET /api/portal/admin/policies": { body: [] },
      "GET /api/portal/admin/modules": { body: [{ key: "m1", title: "Spotting phishing", active: true }] } });
    await tap("Ticketing");
    expectRing($("tEnabled"));
    expectFieldLook($("tUrl"));
    await tap("Policies");
    expectRing($("pcRem"));
    expectRing($("puRem"));
    expectFieldLook($("pcTitle"));
    expectFieldLook($("pcMod"));
    expectFieldLook($("pcBody"));
  });
});
