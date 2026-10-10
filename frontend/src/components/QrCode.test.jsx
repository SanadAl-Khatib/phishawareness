// The QR code of two-step sign-in's set-up is drawn by the page from the
// server's rows of modules (Phase 6b, Gate 1 G7): what a phone's camera sees
// must be exactly those rows, dark on light, inside the light border a reader
// needs.
import React from "react";
import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import QrCode from "./QrCode.jsx";

const ROWS = [
  "1110111",
  "1000001",
  "0011100",
  "1010101",
  "0000000",
  "1100011",
  "1111111",
];
const BORDER = 4;       // the "quiet zone": four light modules on every side (ISO/IEC 18004)

// What is drawn, read back as rows of "1" / "0" over the whole picture.
function drawn(svg) {
  const [, , width, height] = svg.getAttribute("viewBox").split(" ").map(Number);
  const grid = Array.from({ length: height }, () => Array(width).fill("0"));
  const d = svg.querySelector("path").getAttribute("d");
  const runs = [...d.matchAll(/M(\d+) (\d+)h(\d+)v1h-(\d+)z/g)];
  expect(runs.map((r) => r[0]).join("")).toBe(d);            // nothing else is drawn
  for (const [, x, y, w, back] of runs) {
    expect(back).toBe(w);                                      // each run is a closed rectangle
    for (let i = 0; i < Number(w); i += 1) grid[Number(y)][Number(x) + i] = "1";
  }
  return { width, height, rows: grid.map((r) => r.join("")) };
}

test("draws exactly the server's modules, inside a light border of four", () => {
  render(<QrCode rows={ROWS} label="QR code" />);
  const { width, height, rows } = drawn(screen.getByRole("img", { name: "QR code" }));
  expect([width, height]).toEqual([ROWS.length + 2 * BORDER, ROWS.length + 2 * BORDER]);
  const light = "0".repeat(width);
  expect(rows.slice(0, BORDER)).toEqual(Array(BORDER).fill(light));
  expect(rows.slice(-BORDER)).toEqual(Array(BORDER).fill(light));
  expect(rows.slice(BORDER, -BORDER))
    .toEqual(ROWS.map((r) => "0".repeat(BORDER) + r + "0".repeat(BORDER)));
});

test("is dark on a light ground whatever the console's colours are", () => {
  render(<QrCode rows={ROWS} label="QR code" />);
  const svg = screen.getByRole("img", { name: "QR code" });
  const ground = svg.querySelector("rect");
  const size = String(ROWS.length + 2 * BORDER);
  expect(ground.getAttribute("fill")).toBe("#fff");
  expect([ground.getAttribute("width"), ground.getAttribute("height")]).toEqual([size, size]);
  expect(svg.querySelector("path").getAttribute("fill")).toBe("#000");
  expect(svg.firstElementChild).toBe(ground);                 // the ground lies under the modules
  expect(svg.getAttribute("shape-rendering")).toBe("crispEdges");      // no blurred module edges
});

test("is one picture with a name for people who cannot see it", () => {
  render(<QrCode rows={ROWS} label="QR code with this account's key - the same key is written below" />);
  expect(screen.getAllByRole("img")).toHaveLength(1);
  expect(screen.getByRole("img")).toHaveAccessibleName(
    "QR code with this account's key - the same key is written below");
});
