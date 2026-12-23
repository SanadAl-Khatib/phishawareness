// Phase 11a: the administrators' guide writes in bold only what stands on a screen - the name of a page, a button, a
// field or a choice. Each is looked for here in what the console draws (its sources without their comments), so a button
// that is renamed fails here until the guide follows.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { flat, one, part, read } from "./test/documents.js";

const GUIDE = "docs/Administration.md";
const src = join(process.cwd(), "src");
const sources = (dir) => readdirSync(dir).flatMap((name) => {
  const path = join(dir, name);
  if (statSync(path).isDirectory()) return name === "test" ? [] : sources(path);
  return /\.jsx?$/.test(name) && !/\.test\./.test(name) ? [path] : [];
});
// comments out, a JSX entity and an escape as the character they draw
const drawn = () => flat(sources(src).map((path) => readFileSync(path, "utf-8")).join("\n")
  .replace(/\{\/\*[\s\S]*?\*\/\}/g, "").replace(/^\s*\/\/.*$/gm, "").replaceAll("&apos;", "'").replaceAll("\\u00d7", "×"));

test("every name in bold is one the console draws", () => {
  const names = [...new Set([...flat(read(GUIDE)).matchAll(/\*\*(.+?)\*\*/g)].map(([, name]) => name))];
  expect(names.length).toBeGreaterThan(60);
  const text = drawn();
  // a button's words stand between tags or in quotes; the tick names the service by its own name
  const there = (name) => name === "Also check with IPinfo Lite"
    ? text.includes("Also check with {lk.provider}")
    : [`>${name}<`, `> ${name}<`, `>${name} `, `> ${name} <`, `> ${name}{`, `"${name}"`, `"${name}: `, `\`${name}: `]
      .some((words) => text.includes(words))
      || text.includes(`</span>${name}</>`) || text.includes(`/>${name}<`);
  expect(names.filter((name) => !there(name))).toEqual([]);
});

test("the Users tab: who manages whom, as the server has it", () => {
  const text = part(GUIDE, "### Users");
  expect(text).toContain("An organisation administrator invites, changes and removes operators and department viewers. "
    + "Organisation administrators are the super administrator's to manage.");
  const code = read("backend/app/api/manage/users.py");
  expect(code).toContain("if target.role == m.UserRole.org_admin and not actor.is_super_admin:");
  expect(code).toContain('if role == "org_admin" and not actor.is_super_admin:');
});

test("Campaigns: after it is made, the page changes a campaign's status, tier and vector alone", () => {
  const text = part(GUIDE, "### Campaigns");
  expect(text).toContain("After that the page changes a campaign's status, **Edit** changes its tier and its attack vector, "
    + "and **Delete** removes it with its events. Its name and its GoPhish number stay as they are: the console has no "
    + "control to change them.");
  const page = read("frontend/src/components/ManageCampaigns.jsx");
  expect([...page.matchAll(/updateCampaign\(([^)]*)\)/g)].map(([, given]) => given)).toEqual(["tenantId, cid, { status }"]);
  const form = read("frontend/src/components/EditCampaign.jsx");
  expect([...form.matchAll(/change\.(\w+) = /g)].map(([, field]) => field)).toEqual(["tier", "attack_vector"]);
  expect(form).toContain("updateCampaign(tenantId, campaign.id, change)");
  // the server's side of it: a person's sign-in alone opens the change - a service token gives a number, no more -, a
  // local run's is refused, and the sync gives what it does not know a default
  expect(text).toContain("A service token cannot change a campaign either, except that one with the scope `campaigns:link` can "
    + "give it another GoPhish number (`docs/GoPhish_Integration.md`, section 4).");
  expect(read("backend/app/accounts/service_tokens.py")).toContain('"campaigns:link"');
  expect(text).toContain("A local run is listed here too, but its status moves only on the Simulations page, and it has no "
    + "**Edit**: its email was written for its tier and vector.");
  expect(flat(read("backend/app/api/manage/campaigns.py")))
    .toMatch(/@router\.patch\("\/campaigns\/\{campaign_id\}"[^@]*?user: CurrentUser = Depends\(_MANAGE\)/);
  expect(read("backend/app/api/manage/common.py")).toContain('_MANAGE = require_roles("org_admin", "operator")');
  expect(flat(read("backend/app/api/security.py"))).toContain("if not by_cookie and service_tokens.looks_like(token): raise "
    + "HTTPException(status.HTTP_403_FORBIDDEN, SERVICE_TOKEN_REFUSED)");
  expect(text).toContain("A campaign that **Sync now** brings in gets Tier 2 and `credential_harvest`. If that is wrong, "
    + "correct it with **Edit**; the next sync keeps what you chose.");
  expect(text).toContain("The audit log keeps the old and the new value of both.");
  expect(read("backend/app/api/manage/campaigns.py")).toContain('"update_campaign", {"id": campaign_id, **changed})');
  expect(read("backend/app/integrations/gophish_sync.py")).toContain("tier=2, attack_vector=m.AttackVector.credential_harvest,");
});

test("the demo leaves the real install's connections out, and this install's keys in", () => {
  const text = part(GUIDE, "### The demo");
  expect(text).toContain("but not its GoPhish, webhook, beacon and directory settings");
  const left = one("backend/scripts/demo_api.py", /\nTHE_INSTALLS_OWN = \(([\s\S]*?)\)/);
  for (const name of ["GOPHISH_API_KEY", "GOPHISH_WEBHOOK_SECRET", "BEACON_INGEST_TOKEN", "ENTRA_CLIENT_SECRET", "LDAP_URI"]) {
    expect(left).toContain(`"${name}"`);
  }
  expect(left).not.toMatch(/ENCRYPTION|SMTP/);
  for (const off of ['set "NIGHTLY_RECOMPUTE=0"', 'set "SIGN_IN_COUNTRIES=off"']) expect(read("Start-Demo.bat")).toContain(off);
});

test("no name of our own phases, no dash in a comma's place", () => {
  const text = read(GUIDE).replace(/```[\s\S]*?```/g, "").replace(/`[^`]*`/g, "").replace(/"[^"]*"/g, "");
  expect(text).not.toMatch(/Phase \d|chat \d|\bN\d{3,4}\b|[\u2013\u2014]/);
  expect(text.split("\n").filter((line) => !line.startsWith("|") && / - /.test(line))).toEqual([]);
});
