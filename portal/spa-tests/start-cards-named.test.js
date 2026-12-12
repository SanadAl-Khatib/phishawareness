// Phase 8, the fifth browser look's B5-5 (axe `label-content-name-mismatch`, serious, x2 - WCAG 2.5.3): the start
// page's two choices, "I'm an employee" and "I'm an administrator", are cards - buttons that show a title and a line
// under it - and were named by their titles alone (aria-labelledby), the line given as their description
// (aria-describedby): the visible text inside each was not all in its name. A speech user who says what they see ("click
// Do your training") was not understood. Now each card is named by its whole visible text, as a button is by default -
// the title, then the line - with no description repeating it. (jsdom's axe cannot judge this rule - it needs a drawn
// page and leaves it "incomplete" - so the test reads the names the markup gives; the browser look runs axe again.)
import { loadPortal, portalServer, unloadPortal, wait } from "./harness.js";

let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const words = (el) => el.textContent.replace(/\s+/g, " ").trim();
// a button's accessible name as the markup gives it: aria-labelledby's elements' text, else aria-label, else its text
function nameOf(b) {
  const by = b.getAttribute("aria-labelledby");
  if (by) return by.split(/\s+/).map((id) => words($(id))).join(" ");
  return b.getAttribute("aria-label") || words(b);
}
async function startPage() {
  server = portalServer();
  page = loadPortal();
  page.App.landing();
  await wait(200);
  return [...$("view").querySelectorAll(".choose button.card")];
}

describe("the start page's choices are named by everything they show (B5-5)", () => {
  test("each card's name is its title and the line under it - no description says the line again", async () => {
    const cards = await startPage();
    expect(cards.map(nameOf)).toEqual([
      "I'm an employee Do your training, take exams, and acknowledge policies.",
      "I'm an administrator Manage training, policies, results and escalations.",
    ]);
    for (const card of cards) {
      expect(nameOf(card)).toBe(words(card));                       // every word shown is in the name, in its order
      expect(card.hasAttribute("aria-describedby")).toBe(false);
    }
  });

  test("the title still leads the name (said first; a speech user says it) and keeps its id", async () => {
    const cards = await startPage();
    expect(cards.map((c) => nameOf(c).startsWith(words(c.querySelector(".choose-title"))))).toEqual([true, true]);
    expect([$("choose-emp-t").closest("button"), $("choose-adm-t").closest("button")]).toEqual(cards);
  });
});
