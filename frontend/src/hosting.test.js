// Phase 8, FR1 (the security review's RS6): the console is served by a host outside this repository. What that host
// MUST send is written in docs/Administration.md; this test pins the content security policy written there against
// what the page file loads - no inline script, nothing from another origin - and the headers it names.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const root = process.cwd();                                                // run from frontend/
const doc = readFileSync(join(root, "..", "docs", "Administration.md"), "utf-8");
const html = readFileSync(join(root, "index.html"), "utf-8");
// changed on purpose (Phase 8, X8 - the re-review RX): `form-action 'self'` again, as the security review wrote it -
// form-action does not fall back to default-src
const CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
  + "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'";

test("the document names the host's content security policy, word for word", () => {
  expect(doc).toContain("## Serving the console");
  expect(doc).toContain(`Content-Security-Policy: ${CSP}`);
});

// X8: the notes under the policy are as many as the sentence before them says ("Two notes:" had three)
test("the policy's notes are as many as it says", () => {
  const found = doc.match(/(\w+) notes:\n((?: {2}- .*\n(?: {4}.*\n)*)+)/);
  expect(found).not.toBeNull();
  const said = { Two: 2, Three: 3, Four: 4, Five: 5 }[found[1]];
  expect(found[2].split("\n").filter((line) => line.startsWith("  - "))).toHaveLength(said);
});

// N1123: with the API on another origin, the tab's account header (N1005) makes every signed-in request a preflighted
// one - the document says so where connect-src is, and that the backend allows the header (true while its CORS
// allows every header: backend/app/main.py)
test("the document says the account header is preflighted on another origin, and must be let through", () => {
  const serving = doc.slice(doc.indexOf("## Serving the console"), doc.indexOf("\n## ", doc.indexOf("## Serving the console") + 1));
  const note = serving.split("\n  - ").find((n) => n.startsWith("`connect-src 'self'`"));
  expect(note).toBeTruthy();
  for (const words of ["preflighted", "`OPTIONS`", "`X-Console-As`", "`CORS_ORIGINS`"]) expect(note).toContain(words);
  const main = readFileSync(join(root, "..", "backend", "app", "main.py"), "utf-8");
  const at = main.indexOf("    CORSMiddleware,");                         // app.add_middleware(CORSMiddleware, ...)
  expect(at).toBeGreaterThan(-1);
  expect(main.slice(at, main.indexOf("\n)", at))).toContain('allow_headers=["*"]');
});

// form-action 'self' holds while no form of the console posts anywhere: each is sent by script, with no address
test("no form of the console names an address to post to", () => {
  const dir = join(root, "src", "components");
  const files = [join(root, "src", "App.jsx"), ...readdirSync(dir, { recursive: true })
    .filter((f) => String(f).endsWith(".jsx") && !String(f).includes(".test.")).map((f) => join(dir, String(f)))];
  const forms = files.flatMap((f) => [...readFileSync(f, "utf-8").matchAll(/<(form|button|input)\b[^>]*>/g)]
    .map((m) => m[0]));
  expect(forms.some((tag) => tag.startsWith("<form"))).toBe(true);
  for (const tag of forms) expect(tag, tag).not.toMatch(/\b(action|formAction|formaction)=/);
});

test("the page file fits it: every script from this site by its address, no inline script, no other origin", () => {
  const scripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)];
  expect(scripts.length).toBeGreaterThan(0);
  for (const [, attrs, body] of scripts) {
    expect(attrs).toMatch(/\bsrc="\/[^/"]/);                              // this site's own path
    expect(body.trim()).toBe("");                                         // nothing inline
  }
  expect(html).not.toMatch(/(src|href)="(https?:)?\/\//);
  expect(html).not.toMatch(/\son[a-z]+="/);                               // no inline handler
  expect(html).not.toMatch(/<style\b/);                                   // no inline stylesheet
});

test("and the headers beside it: no-cache for the files that name the build, nosniff, the backend's own", () => {
  for (const line of ["Cache-Control: no-cache", "/index.html", "/theme-boot.js", "X-Content-Type-Options: nosniff",
    "X-Frame-Options: DENY", "Referrer-Policy: no-referrer", "Cross-Origin-Opener-Policy: same-origin",
    "Strict-Transport-Security"]) {
    expect(doc, line).toContain(line);
  }
});
