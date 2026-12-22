// How a score's sums are written (Phase 9c, G-b; the manager's N3662, N3650) - no component, no request. The figures are
// the server's; what is chosen here is how many decimals each is written with, so that whoever works a line out from
// what is written on it, and rounds it as a person does, gets the result written beside it. A figure has its usual
// decimals - two, a weight three - and more, five at most, only when its line needs them: "91.2 x weight 0.9997 = 91.17".
// Where five miss it too (about one line in a hundred), the fifth is rounded the other way: less than 0.00001 off, and
// the line comes out right. Used by the drawer (ScoreExplanation.jsx) and the what-if (WhatIf.jsx).
const MOST = 5;

// a figure to at most `places` decimals and no trailing zero: 35.75, 0.5, 160, -10 (and never "-0": String(-0) is "0")
export const figure = (value, places = 2) => String(Number(value.toFixed(places)));

// a figure rounded as a person does, a half away from 0 (a double is off by far less than the 1e-7: 57.505 is 57.51)
export function rounded(value, places) {
  const units = Math.round(Math.abs(value) * 10 ** places + 1e-7) / 10 ** places;
  return value < 0 && units ? -units : units;
}

// the `parts` of a line as it is written, each [its value, its usual decimals, whether the result falls as it grows]:
// the fewest decimals with which the line is `right(...)` - worked out from the parts as written; of two parts the second
// gets more first, so that a sum of today's figures stays as they are. None is right when the answer itself does not add
// up: the usual ones then.
const MORE = [0, 1, 2, 3];
const PAIRS = MORE.flatMap((a) => MORE.map((b) => [a, b])).sort((p, q) => p[0] + p[1] - q[0] - q[1]);
function written(parts, right) {
  const tries = (parts.length === 2 ? PAIRS : MORE.map((n) => parts.map(() => n))).map((more) => parts.map(
    ([value, places], i) => Number(value.toFixed(Math.min(places + more[i], MOST)))));
  // each part's two neighbours to five decimals, first the one that makes the result smaller: from all of those to all
  // of the others, one part at a time, the result goes from below its true value to above it, so one of them is right
  const sides = parts.map(([value, , falls]) => {
    const low = Math.floor(value * 10 ** MOST);
    const both = [low / 10 ** MOST, (low + 1) / 10 ** MOST];
    return falls ? both.reverse() : both;
  });
  const between = [...parts.keys(), parts.length].map((k) => sides.map(([less, more], i) => (i < k ? more : less)));
  return ([...tries, ...between].find((shown) => right(...shown)) || tries[0]).map(String);
}
const same = (worked, result, places) => rounded(worked, places) === Number(result.toFixed(places));
// a weight below 1 is never written as 1: it would say that nothing has faded yet
const told = (weight, value) => weight < 1 || value >= 1;

export const asWeight = (w) => written([[w, 3]], (shown) => told(shown, w))[0];
// the weight of a campaign's risk: r x weight = today's
export const weightFor = (r, w, today) => written([[w, 3]], (shown) => told(shown, w) && same(r * shown, today, 2))[0];
// a sum over the weights' sum, the evidence floor at least: [the sum, the weights' sum] - the average, and the
// Susceptibility Index to one decimal. Below 0 it counts as 0
export const overWeights = (sum, weights, floor, result, places) => written([[sum, 2], [weights, 3, true]],
  (top, under) => told(under, weights) && same(Math.max(0, top / Math.max(under, floor)), result, places));
// alpha x the peak + (1 - alpha) x the average: [the peak, the average]
export const blendOf = (alpha, peak, average, result, places) => written([[peak, 2], [average, 2]],
  (p, a) => same(alpha * p + (1 - alpha) * a, result, places));
// what adds up to the average (below 0, where the average is 0: as usual)
export const partsOf = (parts, average) => written(parts.map((part) => [part, 2]),
  (...shown) => same(shown.reduce((sum, n) => sum + n, 0), average, 2));
// a score before it is rounded to one decimal
export const withoutRounding = (value) => written([[value, 2]], (shown) => same(shown, value, 1))[0];
