// Phase 9c, G-b (the fourteenth check's fig-3; the manager's N3662): how a sum is written (figures.js), so that whoever
// works a line out from what is written on it gets the result written beside it - the weights, the average and the
// Susceptibility Index over their weights, the blend, the parts of the average, the HRS. Worked out here in whole
// numbers (BigInt), as by hand: no double decides which way a half goes. The drawer's and the what-if's own lines are
// held to it in ScoreSums.test.jsx.
import { describe, expect, test } from "vitest";
import { asWeight, blendOf, figure, overWeights, partsOf, rounded, weightFor, withoutRounding } from "./figures.js";
import { byHand, random } from "./test/sums.js";

const places = (text) => (text.split(".")[1] || "").length;

test("a figure: at most two decimals, no trailing zero, never -0", () => {
  expect([35.75, 0.5, 160, -10, 44.2968, 20, -0.001].map((n) => figure(n))).toEqual(["35.75", "0.5", "160", "-10", "44.3",
    "20", "0"]);
  expect([figure(0.70712, 3), figure(57.46, 1)]).toEqual(["0.707", "57.5"]);
});

test("rounded as a person does: a half goes up, away from 0 - whatever a double makes of it", () => {
  expect([rounded(57.505, 2), rounded(1.005, 2), rounded(-8.905, 2), rounded(24.25, 1), rounded(57.45, 1)]).toEqual(
    [57.51, 1.01, -8.91, 24.3, 57.5]);
  expect([rounded(57.5049, 2), rounded(24.2499, 1), rounded(-0.001, 2)]).toEqual([57.5, 24.2, 0]);
});

describe("a weight", () => {
  test("three decimals where they do; more, up to five, where the product needs them", () => {
    expect(weightFor(71.5, 0.5, 35.75)).toBe("0.5");
    expect(weightFor(-10, 0.8908987181403393, -8.908987181403393)).toBe("0.891");
    // the check's own: 58.5 x 0.857 is 50.13, and 50.15 is what the server has
    expect(weightFor(58.5, 0.857244, 58.5 * 0.857244)).toBe("0.8572");
    expect(weightFor(91.2, 0.99968, 91.2 * 0.99968)).toBe("0.9997");
  });

  test("never 1 while it is below 1 - 1 when it is", () => {
    expect(weightFor(91.2, 0.9999999, 91.2 * 0.9999999)).toBe("0.99999");
    expect([asWeight(0.9999999), asWeight(0.9996), asWeight(0.9994), asWeight(1), asWeight(1.9999)]).toEqual(
      ["0.99999", "0.9996", "0.999", "1", "2"]);
    expect(weightFor(91.2, 1, 91.2)).toBe("1");
    expect(overWeights(91.17, 0.99968, 1, 91.17, 2)).toEqual(["91.17", "0.9997"]);
    // the sum as the campaign's own line has it, 91.17 - only the weights' sum gets more; reported alone: 0, not -10
    expect(overWeights(91.170816, 0.99968, 1, 91.170816, 2)).toEqual(["91.17", "0.9997"]);
    expect(overWeights(-9.9968, 0.99968, 1, 0, 2)).toEqual(["-10", "0.9997"]);
  });

  test("the blend, the peak as the line above has it where that does", () => {
    // 0.5 x 70.71 + 0.5 x 44.3 is 57.505, 57.51 by hand; the blend is 57.5037
    expect(blendOf(0.5, 70.71068, 44.29679, 57.503735, 2)).toEqual(["70.71", "44.297"]);
    expect(blendOf(0.5, 70.7061, 44.296, 57.50105, 2)).toEqual(["70.71", "44.296"]);       // 70.706 and 44.3 would do too
    expect(blendOf(0.5, 35.75, 35.75, 35.75, 2)).toEqual(["35.75", "35.75"]);
  });

  test("where five decimals miss it, the fifth is rounded the other way", () => {
    // 50 x 0.2047001 is 10.235005: 10.24, and so is 50 x 0.2047, a half. A hair less, 50 x 0.2046999, is 10.234995:
    // 10.23, where 0.2047 - what it is to four decimals and to five - says 10.24
    expect(weightFor(50, 0.2047001, 10.235005)).toBe("0.2047");
    expect(weightFor(50, 0.2046999, 10.234995)).toBe("0.20469");
    // 0.868752 / 1.3681144 is 0.6349995: 0.63 - and 0.86875 / 1.36811, each to its nearest, 0.635000: 0.64. So the weights'
    // sum goes up, never the sum with it
    expect(overWeights(0.868752, 1.3681144, 1, 0.868752 / 1.3681144, 2)).toEqual(["0.86875", "1.36812"]);
  });

  test("an answer that does not add up is written as it is", () => {
    expect(weightFor(71.5, 0.998, 35.75)).toBe("0.998");
    expect(overWeights(100, 2, 1, 7, 2)).toEqual(["100", "2"]);
  });
});

test("the HRS before it is rounded: named when its two decimals would round the other way", () => {
  expect(withoutRounding(57.4479)).toBe("57.448");
  expect(withoutRounding(57.5037)).toBe("57.5");
  expect(withoutRounding(57.44999999)).toBe("57.44999");
});

describe("over many figures, each line comes out as it is written", () => {
  const next = random(20261222);
  const between = (low, high) => low + (high - low) * next();
  const cents = (low, high) => Math.round(between(low, high) * 100) / 100;
  // what `make` writes: [what it comes to by hand, the result written]; the most decimals it took
  const all = (make) => {
    const wrong = [];
    let most = 0;
    for (let i = 0; i < 4000; i += 1) {
      const { from, came, written } = make();
      most = Math.max(most, ...from.map(places));
      if (came !== written) wrong.push([...from, came, written]);
    }
    return { wrong: wrong.slice(0, 5), most };
  };

  test("a risk x its weight = today's", () => {
    expect(all(() => {
      const [r, w] = [next() < 0.1 ? -10 : cents(0.5, 100), 0.5 ** (between(0, 900) / 180)];
      const text = weightFor(r, w, r * w);
      return { from: [text], came: byHand(({ num }) => num(figure(r)).times(num(text)), 2), written: figure(r * w) };
    })).toEqual({ wrong: [], most: 5 });
  });

  test("a sum over the weights, the evidence floor at least: the average, and the index to one decimal", () => {
    for (const [to, most] of [[2, 5], [1, 5]]) {
      expect(all(() => {
        const [weights, mean] = [between(0.05, 6), between(-5, 100)];
        const result = Math.max(0, (mean * weights) / Math.max(weights, 1));
        const from = overWeights(mean * weights, weights, 1, result, to);
        return { from, came: byHand(({ num, max }) => max(num("0"), num(from[0]).over(max(num(from[1]), num("1")))), to),
          written: figure(result, to) };
      })).toEqual({ wrong: [], most });
    }
  });

  test("the blend", () => {
    expect(all(() => {
      const [alpha, peak, average] = [Math.round(between(0, 20)) / 20, between(0, 100), between(0, 100)];
      const result = alpha * peak + (1 - alpha) * average;
      const from = blendOf(alpha, peak, average, result, 2);
      return { from, came: byHand(({ num }) => num(figure(alpha)).times(num(from[0]))
        .plus(num(figure(1 - alpha)).times(num(from[1]))), 2), written: figure(result) };
    }).wrong).toEqual([]);
  });

  test("the parts of the average", () => {
    const { wrong } = all(() => {
      const parts = Array.from({ length: 1 + Math.floor(between(0, 9)) }, () => between(-3, 30));
      const result = Math.max(0, parts.reduce((sum, n) => sum + n, 0));
      const from = partsOf(parts, result);
      return { from, came: byHand(({ num, max }) => max(num("0"), from.map(num).reduce((sum, n) => sum.plus(n))), 2),
        written: figure(result) };
    });
    expect(wrong).toEqual([]);
  });

  test("the HRS from the figure before it", () => {
    expect(all(() => {
      const value = between(0, 100);
      const text = withoutRounding(value);
      return { from: [text], came: byHand(({ num }) => num(text), 1), written: figure(value, 1) };
    }).wrong).toEqual([]);
  });
});
