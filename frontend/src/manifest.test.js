// Phase 8, O2a: the installable app - its manifest and its icons, and no service worker (the user's decision of 5 Dec,
// U2: the plan's second part, a worker, is not built - so there is no offline mode). The icons are the console's own
// mark (components/icons.jsx, the favicon), drawn by scripts/icons.js with nothing but this repository's Node - no image
// tool installed: this test draws them again and finds the committed files the same, pixel for pixel, and the script's
// mark the page's.
import { Buffer } from "node:buffer";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { inflateSync } from "node:zlib";
import { describe, expect, test } from "vitest";
import { ICONS, MARK, TILE, draw, pieces } from "../scripts/icons.js";
import { css } from "./test/css.js";
import { PRODUCT } from "./product.js";

const root = process.cwd();                                                // run from frontend/
const manifest = JSON.parse(readFileSync(join(root, "public", "manifest.webmanifest"), "utf-8"));
const html = readFileSync(join(root, "index.html"), "utf-8");
// what the guide says of a worker (U2): none, and so no offline mode - its lines joined. Changed on purpose (the
// security review's S56b-4): it went on "so without the host that serves it - stopped, or out of reach - neither the
// page nor the installed app shows anything of the console" - more than the code proves (the browser may still show a
// page from its history); now only what the code does: no worker, and the caching the host and the backend set
const NO_OFFLINE = "**There is no offline mode:** the console has no service worker.";

// a PNG's size and its pixels, straight RGBA - each row filtered "none", as scripts/icons.js writes them
function readPng(file) {
  const bytes = readFileSync(file);
  expect(bytes.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  let at = 8;
  let head = null;
  const data = [];
  while (at < bytes.length) {
    const length = bytes.readUInt32BE(at);
    const type = bytes.toString("latin1", at + 4, at + 8);
    const body = bytes.subarray(at + 8, at + 8 + length);
    if (type === "IHDR") head = { width: body.readUInt32BE(0), height: body.readUInt32BE(4), depth: body[8], kind: body[9] };
    if (type === "IDAT") data.push(body);
    at += 12 + length;
  }
  const raw = inflateSync(Buffer.concat(data));
  const row = head.width * 4;
  const pixels = Buffer.alloc(row * head.height);
  for (let y = 0; y < head.height; y += 1) {
    expect(raw[y * (row + 1)]).toBe(0);                                    // filter "none"
    raw.copy(pixels, y * row, y * (row + 1) + 1, (y + 1) * (row + 1));
  }
  return { ...head, pixels };
}
const icon = (file) => readPng(join(root, "public", "icons", file));

describe("the manifest (O2a)", () => {
  test("names the console as its pages do, opens at its start, in a window of its own", () => {
    expect(manifest.name).toBe(PRODUCT);
    expect(manifest.short_name).toBe("Risk Console");
    expect(manifest.short_name.length).toBeLessThanOrEqual(12);            // a home screen's label, uncut
    expect(manifest).toMatchObject({ id: "/", start_url: "/", scope: "/", display: "standalone", lang: "en",
                                     description: "Risk scoring & analytics" });
  });

  test("its colours are the console's: the mark's tile for the window's bar, the first look's page behind it", () => {
    expect(manifest.theme_color).toBe(TILE);
    expect(manifest.background_color).toBe("#080d12");
    expect(css).toMatch(/--brand:\s*#0a5f67;/);                           // the light palette's brand
    expect(css).toMatch(/--ink-900:\s*#080d12;/);                         // the dark palette's page, the first look
    expect(readFileSync(join(root, "public", "favicon.svg"), "utf-8")).toContain(`fill="${TILE}"`);
  });

  test("lists the mark at 192 and 512 px, one to be masked by the system, and the drawing itself", () => {
    expect(manifest.icons).toEqual([
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
      { src: "/favicon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
    ]);
  });

  test("the guide tells the host how to serve them - their types and caching - and how the icons are made", () => {
    const doc = readFileSync(join(root, "..", "docs", "Administration.md"), "utf-8");
    const words = doc.replace(/\s+/g, " ");                               // the guide's lines wrap anywhere
    expect(words).toContain("its app manifest `/manifest.webmanifest` and the icons under `/icons/`");
    expect(words).toContain("`/fonts/`, `/favicon.svg`, `/manifest.webmanifest` and `/icons/` keep their names");
    expect(doc).toContain("`image/png`, and `application/manifest+json` for the manifest.");
    // changed on purpose (U2, 5 Dec): no worker at all - it said "It has no service worker yet"
    expect(words).toContain(NO_OFFLINE);
    expect(words).not.toContain("neither the page nor the installed app shows anything");     // S56b-4
    // ... and what is kept: the host's caching (its bullet above), the backend's answers never (`no-store`); a console
    // already open says that a request failed - each in the code's own words (S56b-4)
    expect(readFileSync(join(root, "..", "backend", "app", "api", "security_headers.py"), "utf-8"))
      .toContain('headers.setdefault("Cache-Control", "no-store")');
    expect(words).toContain("the backend tells it never to keep its answers (`no-store`)");
    expect(readFileSync(join(root, "src", "api.js"), "utf-8"))
      .toContain('const UNREACHABLE = "The server cannot be reached - check the connection and try again.";');
    expect(words).toContain("(\"The server cannot be reached - check the connection and try again.\")");
    expect(words).toContain("where the browser offers that, from its manifest");
    expect(doc).not.toMatch(/service worker yet/i);
    expect(doc).toContain("`node scripts/icons.js`");
  });

  // DOC3 (chat 57) - what a stopped server leaves on screen (the sixth look's A.7, with S56b-4) - and, CHANGED ON
  // PURPOSE (Phase 8, the user's Gate 2 choice G1a): a page the browser kept in its back-forward cache comes back
  // COVERED until the server confirms the sign-in (away.js hears the page's leaving and return from main.jsx, before
  // the first draw) - with the server stopped it stays covered and says so; the console still has no `unload` or
  // `beforeunload` listener that would keep it out of that cache, and it reads its history again when shown from
  // there (`pageshow`); a reload shows the browser's own error page
  test("the guide says what a stopped server leaves on screen: a kept page covered, a reload the browser's error page", () => {
    const sources = readdirSync(join(root, "src"), { recursive: true }).map(String)
      .filter((f) => /\.(js|jsx)$/.test(f) && !/\.test\./.test(f)).map((f) => readFileSync(join(root, "src", f), "utf-8"));
    for (const text of sources) expect(text).not.toMatch(/addEventListener\(\s*["'](before)?unload["']/);
    expect(readFileSync(join(root, "src", "App.jsx"), "utf-8")).toMatch(/window\.addEventListener\(\s*"pageshow",/);
    const away = readFileSync(join(root, "src", "away.js"), "utf-8");
    expect(away).toMatch(/window\.addEventListener\(\s*"pagehide",/);
    expect(away).toMatch(/window\.addEventListener\(\s*"pageshow",/);
    expect(readFileSync(join(root, "src", "main.jsx"), "utf-8")).toMatch(/\ninstallAway\(\);\n/);
    const words = readFileSync(join(root, "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(words).toContain("A console page the browser kept in its back-forward cache - left for another site, then "
      + "come back to with Back - is covered until the server confirms that its account is still signed in (\"Checking "
      + "your sign-in\"): nothing of the account shows on the browser's word alone. With the server stopped - or with no "
      + "answer from it within ten seconds - the cover stays and says so, with \"Try again\"; Back or Forward between "
      + "the console's own pages still draws them, their reads failing; a reload shows the browser's own error page.");
    // ... the ten seconds (N2403) are away.js's own
    expect(away).toMatch(/const NO_ANSWER_MS = 10_000;/);
    expect(words).not.toContain("is shown as it was, with its data");
  });

  // U2: nothing of the console registers a service worker - nothing keeps a copy of it to open without its server
  test("no file of the console registers a service worker", () => {
    const files = (dir) => readdirSync(dir, { recursive: true }).map(String)
      .filter((f) => /\.(js|jsx)$/.test(f) && !/\.test\./.test(f)).map((f) => join(dir, f));
    const texts = [html, ...[...files(join(root, "src")), ...files(join(root, "public")), ...files(join(root, "scripts"))]
      .map((f) => readFileSync(f, "utf-8"))];
    expect(texts.length).toBeGreaterThan(40);
    for (const text of texts) expect(text).not.toMatch(/serviceWorker/);
  });

  test("the page names it - and the icon a phone's home screen takes when it reads no manifest", () => {
    expect(html).toContain('<link rel="manifest" href="/manifest.webmanifest" />');
    expect(html).toContain('<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png" />');
  });
});

describe("the icons are the console's mark (O2a)", () => {
  test("the script draws the mark the page draws - and the favicon", () => {
    const jsx = readFileSync(join(root, "src", "components", "icons.jsx"), "utf-8");
    const mark = jsx.slice(jsx.indexOf("export function Mark"), jsx.indexOf("</svg>", jsx.indexOf("export function Mark")));
    const svg = readFileSync(join(root, "public", "favicon.svg"), "utf-8");
    expect(mark).toContain(`strokeWidth="${MARK.stroke}"`);
    expect(svg).toContain(`stroke-width="${MARK.stroke}"`);
    for (const d of MARK.paths) {
      expect(mark).toContain(`<path d="${d}" />`);
      expect(svg).toContain(`<path d="${d}"/>`);
    }
    for (const { cx, cy, r } of MARK.dots) {
      expect(mark).toContain(`<circle cx="${cx}" cy="${cy}" r="${r}" />`);
      expect(svg).toContain(`<circle cx="${cx}" cy="${cy}" r="${r}"/>`);
    }
    expect(mark.match(/<(path|circle)\b/g)).toHaveLength(MARK.paths.length + MARK.dots.length);
  });

  test.each(ICONS)("$file is the script's drawing, $size px square", (made) => {
    const found = icon(made.file);
    expect([found.width, found.height, found.depth, found.kind]).toEqual([made.size, made.size, 8, 6]);
    expect(found.pixels.equals(draw(made))).toBe(true);                    // else: node scripts/icons.js
  });

  test("an icon for any shape is the favicon's tile, rounded - its corners clear; the others fill the square", () => {
    const at = (png, x, y) => [...png.pixels.subarray((y * png.width + x) * 4, (y * png.width + x) * 4 + 4)];
    for (const made of ICONS) {
      const png = icon(made.file);
      const corner = at(png, 0, 0);
      expect(corner[3], made.file).toBe(made.shape === "rounded" ? 0 : 255);
      expect(at(png, made.size >> 1, made.size - 2), made.file).toEqual([10, 95, 103, 255]);   // the tile's teal
    }
  });

  test("the one to be masked keeps the whole mark inside the safe circle (40 % of its size from the centre)", () => {
    const png = icon("maskable-512.png");
    const half = png.width / 2;
    let marked = 0;
    for (let y = 0; y < png.height; y += 1) {
      for (let x = 0; x < png.width; x += 1) {
        const i = (y * png.width + x) * 4;
        if (png.pixels[i] === 10 && png.pixels[i + 1] === 95 && png.pixels[i + 2] === 103) continue;   // the tile
        marked += 1;
        expect(Math.hypot(x + 0.5 - half, y + 0.5 - half)).toBeLessThan(0.4 * png.width);
      }
    }
    expect(marked).toBeGreaterThan(1000);                                  // the mark is drawn
  });
});

// the script reads a path as SVG does - the commands the mark uses, absolute and relative (its own checks: the mark
// alone would leave most of them unread)
describe("the script reads a path as SVG does (O2a)", () => {
  const close = (got, want) => want.forEach((n, i) => expect(got[i]).toBeCloseTo(n, 6));
  const middle = (d) => pieces(d)[15].slice(2);                         // an arc's 16th of its 32 steps: half way

  test("lines: M L H V Z, a pair after M a line, and their relative forms", () => {
    expect(pieces("M0 0L10 0H20V5Z")).toEqual([[0, 0, 10, 0], [10, 0, 20, 0], [20, 0, 20, 5], [20, 5, 0, 0]]);
    expect(pieces("m1 1l2 0h3v4z")).toEqual([[1, 1, 3, 1], [3, 1, 6, 1], [6, 1, 6, 5], [6, 5, 1, 1]]);
    expect(pieces("M0 0 5 0 5 5")).toEqual([[0, 0, 5, 0], [5, 0, 5, 5]]);
  });

  test("an arc: its sweep picks the side, its large flag the long way round", () => {
    close(middle("M0 0A5 5 0 0 1 10 0"), [5, -5]);                        // clockwise on the screen: over the top
    close(middle("M0 0A5 5 0 0 0 10 0"), [5, 5]);
    close(middle("M0 0A10 10 0 0 1 10 0"), [5, -(10 - Math.sqrt(75))]);   // the short way: just over the line
    close(middle("M0 0A10 10 0 1 1 10 0"), [5, -(10 + Math.sqrt(75))]);   // the long way round, over the top
    close(middle("M0 0A10 10 0 1 0 10 0"), [5, 10 + Math.sqrt(75)]);      // ... and anticlockwise, under it
    expect(pieces("M2 3a5 5 0 0 1 10 0")).toEqual(pieces("M2 3A5 5 0 0 1 12 3"));   // relative: from where it is
  });

  test("an arc too small for its ends grows until it reaches them; a turned one is turned", () => {
    close(middle("M0 0A1 1 0 0 1 10 0"), [5, -5]);
    close(middle("M0 0A10 5 90 0 1 0 20"), [5, 10]);                       // its long axis turned upright
  });

  test("a command the mark does not use is refused, never drawn wrong", () => {
    expect(() => pieces("M0 0Q1 1 2 2")).toThrow(/does not use: Q/);
  });
});
