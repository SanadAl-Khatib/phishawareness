// Phase 8, FR1 (the security review's RS6): the console is served by a host outside this repository. What that host
// MUST send is written in docs/Administration.md; this test pins the content security policy written there against
// what the page file loads - no inline script, nothing from another origin - and the headers it names.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const root = process.cwd();                                                // run from frontend/
const doc = readFileSync(join(root, "..", "docs", "Administration.md"), "utf-8");
const html = readFileSync(join(root, "index.html"), "utf-8");
const CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
  + "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'";

test("the document names the host's content security policy, word for word", () => {
  expect(doc).toContain("## Serving the console");
  expect(doc).toContain(`Content-Security-Policy: ${CSP}`);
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
