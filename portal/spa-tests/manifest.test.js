// Phase 8, the portal plan's item 17a: the installable app - its manifest and its icons, and no service worker (the
// user's decision of 5 Dec, U2: the plan's second part, a worker, is not built - so there is no offline mode). The
// icons are the console's (N702: one mark for both apps, on the same tile): the same files - held equal here, so a new
// mark there is not missed here.
import { readdirSync, readFileSync } from "node:fs";
import { basename, join } from "node:path";
import process from "node:process";
import { CSS, loadPortal, unloadPortal } from "./harness.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");     // run from frontend/
const CONSOLE_ICONS = join(process.cwd(), "public", "icons");
const manifest = JSON.parse(readFileSync(join(STATIC, "manifest.webmanifest"), "utf-8"));
const INDEX = readFileSync(join(STATIC, "index.html"), "utf-8");
const file = (src) => readFileSync(join(STATIC, ...src.split("/").filter(Boolean)));
// a PNG's width and height (its IHDR chunk)
const pngSize = (bytes) => {
  expect(bytes.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  return `${bytes.readUInt32BE(16)}x${bytes.readUInt32BE(20)}`;
};

afterEach(() => unloadPortal());

test("names the portal as its pages do, opens at its start, in a window of its own", () => {
  const page = loadPortal();
  expect(manifest.name).toBe(page.App.PRODUCT);
  expect(manifest.short_name).toBe("Awareness");
  expect(manifest.short_name.length).toBeLessThanOrEqual(12);            // a home screen's label, uncut
  expect(manifest).toMatchObject({ id: "/", start_url: "/", scope: "/", display: "standalone", lang: "en",
                                   description: "Awareness training, policies and remediation" });
});

test("its colours: the mark's tile for the window's bar, the dark palette's page behind it - as the page's own", () => {
  expect(manifest.theme_color).toBe("#0a5f67");
  expect(file("/favicon.svg").toString("utf-8")).toContain(`fill="${manifest.theme_color}"`);
  expect(CSS).toMatch(new RegExp(`--accent:${manifest.theme_color};`));
  expect(manifest.background_color).toBe("#080d12");
  expect(CSS).toMatch(new RegExp(`--bg:${manifest.background_color};`));   // the dark palette's page, the first look
});

test("each icon it lists is a file of the page; each PNG is the size it says - and the console's own", () => {
  expect(manifest.icons.map((i) => i.purpose)).toEqual(["any", "any", "maskable", "any"]);
  for (const icon of manifest.icons) {
    const bytes = file(icon.src);
    if (icon.type === "image/svg+xml") {
      expect([icon.src, icon.sizes]).toEqual(["/favicon.svg", "any"]);
      continue;
    }
    expect(icon.type).toBe("image/png");
    expect(pngSize(bytes)).toBe(icon.sizes);
    expect(bytes.equals(readFileSync(join(CONSOLE_ICONS, basename(icon.src)))), icon.src).toBe(true);
  }
});

test("index.html links the manifest, and the icon a phone's home screen takes without one", () => {
  expect(INDEX).toMatch(/<link rel="manifest" href="\/manifest\.webmanifest">/);
  expect(INDEX).toMatch(/<link rel="apple-touch-icon" href="\/icons\/apple-touch-icon\.png">/);
  const touch = file("/icons/apple-touch-icon.png");
  expect(pngSize(touch)).toBe("180x180");
  expect(touch.equals(readFileSync(join(CONSOLE_ICONS, "apple-touch-icon.png")))).toBe(true);
});

// U2 (5 Dec): the page registers no service worker - nothing of the page's own keeps the portal working without its
// server. The portal's guide says what is true (it said "no service worker yet"); it is read as a file, its lines
// joined. Changed on purpose (the security review's S56b-4): it went on "so without its server - stopped, or out of
// reach - neither the page nor the installed app shows anything of the portal" - more than the code proves (the
// browser may still show a page from its history); the caching it does set is held in guide-page.test.js
const NO_OFFLINE = "**There is no offline mode:** the portal has no service worker.";
test("the page registers no service worker, and the portal's guide says there is no offline mode", () => {
  const js = join(STATIC, "js");
  const scripts = [INDEX, file("/app.js").toString("utf-8"),
                   ...readdirSync(js).map((name) => readFileSync(join(js, name), "utf-8"))];
  expect(scripts.length).toBeGreaterThan(5);
  for (const text of scripts) expect(text).not.toMatch(/serviceWorker/);
  const guide = readFileSync(join(process.cwd(), "..", "docs", "PORTAL_GUIDE.md"), "utf-8").replace(/\s+/g, " ");
  expect(guide).toContain(NO_OFFLINE);
  expect(guide).not.toContain("neither the page nor the installed app shows anything");       // S56b-4
  expect(guide).toContain("can be installed as an app of its own where the browser offers that, from its manifest");
  expect(guide).not.toMatch(/service worker yet/i);
});
