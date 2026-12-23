// Working a written line out as by hand, for the tests of what the score's sums say (Phase 9c, G-b; figures.js): in
// whole numbers, so that nothing but the written figures decides the result.
// - `byHand(work, places)`: `work({num, max})` builds the sum of written figures - num("91.2").times(num("0.9997")),
//   .plus, .over -; answers it rounded, a half away from 0, as the console writes a figure ("91.17", "44.3").
// - `random(seed)`: the same numbers from 0 to 1 at every run.
class Exact {
  constructor(top, under) { this.top = under < 0n ? -top : top; this.under = under < 0n ? -under : under; }
  times(b) { return new Exact(this.top * b.top, this.under * b.under); }
  plus(b) { return new Exact(this.top * b.under + b.top * this.under, this.under * b.under); }
  over(b) { return new Exact(this.top * b.under, this.under * b.top); }
  less(b) { return this.top * b.under < b.top * this.under; }
}
function num(text) {
  if (!/^-?\d+(\.\d+)?$/.test(text)) throw new Error(`no figure: ${text}`);
  const [whole, part = ""] = text.split(".");
  return new Exact(BigInt(whole + part), 10n ** BigInt(part.length));
}
const max = (a, b) => (a.less(b) ? b : a);

export function byHand(work, places) {
  const { top, under } = work({ num, max });
  const size = top < 0n ? -top : top;
  const units = (2n * size * 10n ** BigInt(places) + under) / (2n * under);          // a half goes up
  const text = String(units).padStart(places + 1, "0");
  const value = places ? `${text.slice(0, -places)}.${text.slice(-places)}`.replace(/\.?0+$/, "") : text;
  return top < 0n && units ? `-${value}` : value;
}

export function random(seed) {
  let state = seed;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 2 ** 32;
  };
}
