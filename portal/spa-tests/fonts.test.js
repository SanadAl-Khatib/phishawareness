// Phase 8, item 3 (decision 7, N701, N704): the portal page draws its words in three families served by the portal
// itself - IBM Plex Sans for text, Space Grotesk for headings, IBM Plex Mono for codes and numbers - from the npm
// registry's Fontsource packages 5.3.0 (OFL-1.1), never from another site. Each weight has its latin AND its
// latin-ext file, each face with its subset's unicode-range, so a name with accents (Dvořák) is drawn in the same
// face: fourteen files. Two latin files are preloaded.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { CSS } from "./harness.js";
import { ROOT, RULES } from "./cascade.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");
const FONTS = join(STATIC, "fonts");
const INDEX = readFileSync(join(STATIC, "index.html"), "utf-8");
const WEIGHTS = { "ibm-plex-sans": [400, 500, 600], "ibm-plex-mono": [400, 500], "space-grotesk": [500, 600] };
const FAMILY = { "ibm-plex-sans": "IBM Plex Sans", "ibm-plex-mono": "IBM Plex Mono", "space-grotesk": "Space Grotesk" };
const FILES = Object.entries(WEIGHTS).flatMap(([family, weights]) => weights.flatMap((w) =>
  ["latin", "latin-ext"].map((subset) => `${family}-${subset}-${w}-normal.woff2`)));
// the subsets' ranges, as Fontsource 5.3.0's own style sheets give them (google-fonts' latin and latin-ext)
const RANGE = {
  latin: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,"
    + "U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
  "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,"
    + "U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
};
// every @font-face of the style sheet: its declarations
const FACES = [...CSS.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/@font-face\s*\{([^}]*)\}/g)].map((m) =>
  Object.fromEntries(m[1].split(";").filter((d) => d.includes(":")).map((d) => {
    const at = d.indexOf(":");
    return [d.slice(0, at).trim(), d.slice(at + 1).trim()];
  })));

describe("the fonts (decision 7)", () => {
  test("the portal serves exactly the fourteen files, and each family's licence beside them", () => {
    const here = existsSync(FONTS) ? readdirSync(FONTS) : [];
    expect(here.filter((f) => f.endsWith(".woff2")).sort()).toEqual([...FILES].sort());
    for (const family of Object.keys(WEIGHTS)) {
      const licence = join(FONTS, `LICENSE-${family}.txt`);
      expect(existsSync(licence) && readFileSync(licence, "utf-8")).toContain("SIL Open Font License, Version 1.1");
    }
    expect(existsSync(join(FONTS, "README.txt")) && readFileSync(join(FONTS, "README.txt"), "utf-8"))
      .toMatch(/@fontsource\/ibm-plex-sans[\s\S]*5\.3\.0/);
  });

  test("one face per file - its family, weight and subset's range; shown at once in a fallback, never invisible", () => {
    expect(FACES.map((f) => f.src.match(/^url\("\/fonts\/([^"]+)"\) format\("woff2"\)$/)?.[1]).sort())
      .toEqual([...FILES].sort());
    for (const face of FACES) {
      const [, family, subset, weight] = face.src.match(/\/fonts\/([a-z-]+?)-(latin(?:-ext)?)-(\d+)-normal/);
      expect([face["font-family"], face["font-weight"], face["font-style"], face["font-display"]])
        .toEqual([`"${FAMILY[family]}"`, weight, "normal", "swap"]);
      expect(face["unicode-range"].replace(/\s+/g, "")).toBe(RANGE[subset]);
    }
  });

  test("nothing is fetched from another site: every url() of the style sheet is a file of the page", () => {
    const urls = [...CSS.matchAll(/url\(\s*["']?([^"')]+)["']?\s*\)/g)].map((m) => m[1]);
    expect(urls.length).toBe(FILES.length);
    for (const url of urls) {
      expect(url.startsWith("/fonts/")).toBe(true);
      expect(existsSync(join(STATIC, url))).toBe(true);
    }
  });

  test("text, headings, codes and numbers use the three families, each with the system's fonts behind it", () => {
    expect(ROOT["--sans"]).toMatch(/^"IBM Plex Sans",\s*system-ui,/);
    expect(ROOT["--display"]).toMatch(/^"Space Grotesk",\s*"IBM Plex Sans",/);
    expect(ROOT["--mono"]).toMatch(/^"IBM Plex Mono",\s*ui-monospace,/);
    const decl = (selector, prop) => RULES.find((r) => r.selectors.join(",") === selector)?.decls[prop];
    expect(decl("body", "font-family")).toBe("var(--sans)");
    expect(decl("h1,h2,h3", "font-family")).toBe("var(--display)");
    expect(decl("code,pre,.mono", "font-family")).toBe("var(--mono)");
    expect(decl("code.key,.codes code", "font-family")).toBe("var(--mono)");
  });

  test("index.html preloads two latin files - the text's and the headings' - as fonts of this site", () => {
    const preloads = [...INDEX.matchAll(/<link rel="preload" href="\/fonts\/([^"]+)" as="font" type="font\/woff2" crossorigin>/g)]
      .map((m) => m[1]);
    expect(preloads).toEqual(["ibm-plex-sans-latin-400-normal.woff2", "space-grotesk-latin-600-normal.woff2"]);
    expect(INDEX.match(/rel="preload"/g)).toHaveLength(2);
  });
});
