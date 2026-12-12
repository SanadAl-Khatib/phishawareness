// What is modal keeps the page behind it out of reach - for a screen reader's cursor too - while ANY of it is open
// (Phase 8, X1 - N1016). Two owners once wrote one attribute: React's `inert` on `main` and the skip link (the phone
// drawer, the code question) and each Dialog's own list, so the code question answered over a person's drawer took
// the attribute the drawer still counted on. Now every holder counts here: an element is inert while one holds it,
// and live again only when the last one lets go. The one owner of `inert` on the shell's children.
const holds = new Map();      // element -> how many hold it

// Holds `elements` inert; the function it gives back lets go (once). One made inert by something that does not
// count here is that one's: neither held nor ever freed here (FX21's rule).
export function holdInert(elements) {
  const mine = elements.filter((el) => el && (holds.has(el) || !el.hasAttribute("inert")));
  for (const el of mine) {
    const n = holds.get(el) ?? 0;
    holds.set(el, n + 1);
    if (n === 0) el.setAttribute("inert", "");
  }
  let held = true;
  return () => {
    if (!held) return;
    held = false;
    for (const el of mine) {
      const n = (holds.get(el) ?? 1) - 1;
      if (n > 0) {
        holds.set(el, n);
      } else {
        holds.delete(el);
        el.removeAttribute("inert");
      }
    }
  };
}
