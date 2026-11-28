// Phase 8, S4: the console's own fonts (N701, N704) - IBM Plex Sans for the text, IBM Plex Mono for numbers and
// codes, Space Grotesk for the headings: Fontsource 5.3.0's files, served from /fonts/ and never from another site.
// Each weight comes in two subsets, latin and latin-ext, each face with the package's own unicode-range, so a name
// with its accents (Dvořák) is drawn in one face and the latin-ext file is fetched only when a page needs it.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";

const root = process.cwd();                                               // run from frontend/
const css = readFileSync(join(root, "src", "styles.css"), "utf-8");
const html = readFileSync(join(root, "index.html"), "utf-8");
const FONTS = join(root, "public", "fonts");
const files = readdirSync(FONTS);

// each package's unicode.json - the same two ranges in all three packages
const RANGE = {
  latin: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,"
    + "U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
  "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,"
    + "U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
};
const WANTED = [
  ["IBM Plex Sans", "ibm-plex-sans", [400, 500, 600]],
  ["IBM Plex Mono", "ibm-plex-mono", [400, 500]],
  ["Space Grotesk", "space-grotesk", [500, 600]],
];
const faces = [...css.matchAll(/@font-face\s*\{([^}]*)\}/g)].map((m) => m[1]);
const prop = (decls, name) => decls.match(new RegExp(`(?:^|[;{\\s])${name}:\\s*([^;]+);`))?.[1].trim();
const FILE = /^url\("\/fonts\/(([a-z-]+)-(latin|latin-ext)-(\d00)-normal\.woff2)"\) format\("woff2"\)$/;
const ruleOf = (selector) => {
  const m = css.match(new RegExp(`(^|\\n)${selector.replace(/[.*[\]"=()]/g, "\\$&")}\\s*\\{([^}]*)\\}`));
  if (!m) throw new Error(`no rule ${selector}`);
  return m[2];
};

describe("the console's fonts", () => {
  test("fourteen faces: each family's weights, each in latin and latin-ext (N704)", () => {
    const want = WANTED.flatMap(([family, , weights]) => weights.flatMap((w) => ["latin", "latin-ext"]
      .map((subset) => `${family} ${w} ${subset}`)));
    const have = faces.map((f) => `${prop(f, "font-family").replace(/"/g, "")} ${prop(f, "font-weight")} `
      + `${prop(f, "src").match(FILE)?.[3]}`);
    expect(have.sort()).toEqual(want.sort());
    expect(have).toHaveLength(14);
  });

  test("each face: a woff2 file of ours under /fonts/, its package's own range, swap, normal style", () => {
    for (const face of faces) {
      const src = prop(face, "src").match(FILE);
      expect(src, prop(face, "src")).not.toBeNull();
      const [, file, slug, subset, weight] = src;
      expect(WANTED.find(([family]) => `"${family}"` === prop(face, "font-family"))[1], file).toBe(slug);
      expect(prop(face, "font-weight"), file).toBe(weight);
      expect(files, file).toContain(file);
      expect(readFileSync(join(FONTS, file)).subarray(0, 4).toString("latin1"), file).toBe("wOF2");
      expect(prop(face, "unicode-range").replace(/\s+/g, ""), file).toBe(RANGE[subset]);
      expect(prop(face, "font-display"), file).toBe("swap");
      expect(prop(face, "font-style"), file).toBe("normal");
    }
  });

  test("no file in /fonts/ that no face uses", () => {
    const used = faces.map((f) => prop(f, "src").match(FILE)?.[1]);
    expect(files.filter((f) => f.endsWith(".woff2")).sort()).toEqual(used.sort());
  });

  test("the stacks name the faces loaded first - and no font that is never loaded", () => {
    expect(prop(ruleOf(":root"), "--sans")).toMatch(/^"IBM Plex Sans", /);
    expect(prop(ruleOf(":root"), "--mono")).toMatch(/^"IBM Plex Mono", /);
    expect(prop(ruleOf(":root"), "--display")).toMatch(/^"Space Grotesk", "IBM Plex Sans", /);
    expect(css).not.toMatch(/"Inter"|"JetBrains Mono"/);
    // every other rule takes a stack by its token (or inherits one) - none of its own
    const own = [...css.replace(/@font-face\s*\{[^}]*\}/g, "").matchAll(/font-family:\s*([^;}]+)/g)]
      .map((m) => m[1].trim()).filter((v) => !/^(var\(--(sans|mono|display)\)|inherit)$/.test(v));
    expect(own).toEqual([]);
  });

  test("the headings are set in the display face", () => {
    for (const sel of [".page-title", ".brandmark .title", ".login-title", ".modal h2", ".two-step h3, .code-form h3",
      ".security h3"]) {
      expect(ruleOf(sel), sel).toMatch(/font-family:\s*var\(--display\)/);
    }
  });

  test("no text is set heavier than its family's heaviest face - so no browser fakes a bold", () => {
    const heaviest = { "--mono": 500, "--display": 600 };
    for (const [, selector, decls] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const family = decls.match(/font-family:\s*var\((--[a-z]+)\)/)?.[1];
      const weight = Number(decls.match(/font-weight:\s*(\d+)/)?.[1] || 0);
      if (family in heaviest) expect(weight, selector.trim()).toBeLessThanOrEqual(heaviest[family]);
    }
  });

  test("nothing is fetched from another site: no @import, no remote URL", () => {
    expect(css).not.toMatch(/@import/);
    expect(css).not.toMatch(/url\(\s*["']?(https?:)?\/\//);
    expect(html).not.toMatch(/(href|src)="(https?:)?\/\//);
  });

  test("the page preloads two latin files: the text's and the headings'", () => {
    const preloads = [...html.matchAll(/<link [^>]*rel="preload"[^>]*>/g)].map((m) => m[0]);
    expect(preloads.map((l) => l.match(/href="\/fonts\/([^"]+)"/)?.[1])).toEqual([
      "ibm-plex-sans-latin-400-normal.woff2", "space-grotesk-latin-600-normal.woff2"]);
    for (const link of preloads) {
      expect(link).toMatch(/ as="font"/);
      expect(link).toMatch(/ type="font\/woff2"/);
      expect(link).toMatch(/ crossorigin[ >/]/);                // a font is fetched in CORS mode, preloaded too
    }
  });

  test("each family's licence and a note naming package and version are beside the files", () => {
    for (const [, slug] of WANTED) {
      expect(readFileSync(join(FONTS, `LICENSE-${slug}.txt`), "utf-8"), slug)
        .toMatch(/SIL Open Font License, Version 1\.1/);
      expect(readFileSync(join(FONTS, "README.txt"), "utf-8")).toMatch(new RegExp(`@fontsource/${slug} 5\\.3\\.0`));
    }
  });
});
