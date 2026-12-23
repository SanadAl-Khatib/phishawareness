// Phase 11a: SECURITY.md is what a security reviewer and the judges read, so the names and numbers its sentences rest
// on are held to the code that sets them (the pattern of SecurityClaude.test.js, which holds what it says of Claude and
// the local runs). The final security review found sentences there that the code had left behind: five endpoints for the
// portal's token where there were seven, internal hosts that "cannot" be blocked and were, a delete kept for
// administrators that an operator could make, an outside service nobody was told of (docs-3 to docs-12, be-data-12,
// po-app-12, po-auth-8, ai-sim-4). The two .env.example files are held here too: every setting the apps read is in them.
import { readdirSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { flat, number, one, part, read } from "./test/documents.js";

const DOC = "SECURITY.md";
const PA = "backend/app";
const PORTAL = "portal/app";
const section = (name) => part(DOC, name);
const minutes = (path, name) => Number(one(path, new RegExp(`\\n${name} = timedelta\\(minutes=(\\d+)\\)`)));
const hours = (path, name) => Number(one(path, new RegExp(`\\n${name} = timedelta\\(hours=(\\d+)\\)`)));
// a function of a Python file, from its `def` to the next line at the margin
const body = (path, name) => one(path, new RegExp(`\\ndef ${name}\\(([\\s\\S]*?)(?:\\n(?=[^\\s)])|$)`));

test("the portal's token: the endpoints it opens are the router's, all seven, and the daily bounds are its own", () => {
  const router = `${PA}/api/routes_portal.py`;
  const routes = [...read(router).matchAll(/\n@router\.(get|post)\("([^"]+)"/g)].map(([, how, at]) => `\`${how.toUpperCase()} ${at}\``);
  const text = section("### Service tokens and the portal's token");
  expect(routes).toHaveLength(7);
  expect(text).toContain("It opens seven endpoints below `/api/v1/tenants/{tenant_id}/portal`");
  expect([...text.matchAll(/`(?:GET|POST) \/[^`]+`/g)].map((found) => found[0]).sort()).toEqual([...routes].sort());
  // ... and each asks for the token
  expect(read(router).match(/Depends\(require_portal_token\)/g)).toHaveLength(7);
  expect(text).toContain(`${number(router, "ALERTS_A_DAY")} a day for the organisation (and `
    + `${number(router, "COUNTRY_ALERTS_A_DAY")} of the two country kinds)`);
  expect(section("## 2. Trust boundaries")).toContain("The seven endpoints for portals (section 3), and its word counts for the "
    + "address an administrator signs in from");
  expect(read(DOC)).not.toMatch(/five endpoints|persists\s+nothing/);
});

test("a local run's page shows the organisation's id and the beacon token, and the table says so", () => {
  expect(read(`${PA}/api/sim_landing.py`)).toContain('{"endpoint": SIGNALS, "tenantId": tenant_id, "token": token}');
  const row = one(DOC, /\n(\| A local run's link [^\n]*)/);
  expect(row).toContain("The page shows the organisation's id and the beacon token, and nothing of a person");
  expect(row).not.toContain("reads nothing back");
});

test("who may delete: an operator the platform's campaigns and people, an administrator alone GoPhish's and accounts", () => {
  const gate = (file, route) => one(`${PA}/api/manage/${file}.py`,
    new RegExp(`\\n@router\\.delete\\("${route}"[\\s\\S]*?user: CurrentUser = Depends\\((\\w+)\\)`));
  expect([gate("campaigns", "/campaigns/{campaign_id}"), gate("roster", "/employees/{employee_id}")]).toEqual(["_MANAGE", "_MANAGE"]);
  expect([gate("gophish", "/integration/gophish/campaigns/{gophish_id}"), gate("users", "/users/{user_id}")]).toEqual(["_ADMIN", "_ADMIN"]);
  // ... of their own organisation alone (chat 76, G9): refused under another's address, and looked up within their own
  for (const [file, name] of [["campaigns", "delete_campaign"], ["roster", "delete_employee"]]) {
    expect(body(`${PA}/api/manage/${file}.py`, name), name).toMatch(/\n {4}enforce_tenant\(user, tenant_id\)\n[\s\S]*?tenant_id=tenant_id, id=/);
  }
  expect(read(`${PA}/api/manage/common.py`)).toMatch(/\n_MANAGE = require_roles\("org_admin", "operator"\)\n_ADMIN = require_roles\("org_admin"\)\n/);
  const text = section("### Who may do what");
  expect(text).toContain("| Delete a campaign in GoPhish itself | yes | no | no |");
  expect(text).toMatch(/\| Make, change and delete campaigns and people;[^|]*\| yes \| yes \| no \|/);
  expect(text).toContain("An operator can delete any campaign of their organisation with its events and scores, and any person with theirs.");
  expect(text).toContain("the audit log keeps the deleted one's id, not its name. Of a person it also keeps marks, an HMAC-SHA256 of the address and of the ids GoPhish gave them");
  for (const [file, kept] of [["campaigns", String.raw`"delete_campaign", \{"id": \w+\}\)`],
    ["roster", String.raw`"delete_employee", \{"id": \w+, "removed": marks\}\)`]]) {
    expect(read(`${PA}/api/manage/${file}.py`)).toMatch(new RegExp(kept));
  }
  // chat 77 (people-11, N3964): the mark of an earlier address, and the entries that hold an address itself
  expect(text).toContain("A change of a person's address leaves such a mark of the earlier one.");
  expect(read(`${PA}/integrations/removed.py`)).toContain('detail={"id": employee_id, "before": mark(tenant_id, before)}');
  expect(text).toContain("Six kinds of entries hold a person's address itself, and keep it after the person was deleted");
  expect(read(`${PA}/api/manage/roster.py`)).toContain('"create_employee", {"email": body.email})');
  expect(read(`${PA}/integrations/gophish_webhook.py`)).toContain('detail={"campaign_ref": gp_campaign, "email": email,');
  expect(read(`${PA}/api/routes_portal.py`)).toMatch(/action=ALERT_ACTION,\s+created_at=now, detail=\{"email": email,/);
  // ... and two more that the readers of 23 December found (chat 78): the portal names its employee by their address
  expect(read(`${PA}/api/routes_auth.py`)).toMatch(/action=WIDER_ACTION,[^}]*detail=\{\s+"employee": body\.employee,/);
  expect(read(`${PA}/api/routes_auth.py`)).toMatch(/two_step\.step_up\(db, user, body\.code, f"portal_\{body\.at\}",\s+employee=body\.employee,/);
  // ... and that of the upgrade that merged two records of one address (chat 78, edges-8)
  expect(read(`${PA}/db/maintenance.py`)).toMatch(/detail = \{"email": email, [^}]*\}[\s\S]*?action="merge_duplicate_employee", detail=detail,/);
  const kinds = read(DOC).split("hold a person's address itself, and keep it after the person was deleted:\n\n")[1].split("\n\n")[0];
  expect(kinds.match(/^- that of /gm)).toHaveLength(6);
});

test("which changes ask for a code, and which do not", () => {
  const asks = section("### Two-step sign-in");
  // the user's word at the gate, 23 December 2026: what outlives a stolen session asks for one
  expect(asks).toContain("- the invitation of a new account, and a new organisation, which invites its administrator;");
  expect(asks).toContain("- a higher role for an account (department viewer, operator, organisation administrator, the lowest first);");
  expect(asks).toContain("- a service token for scripts, and a new webhook secret, beacon token or portal service token;");
  for (const [file, name] of [["manage/users", "invite_user"], ["manage/users", "update_user"], ["manage/service_tokens", "make_service_token"],
    ["manage/integration", "rotate_integration_secret"], ["routes_organisations", "create_organisation"]]) {
    expect(body(`${PA}/api/${file}.py`, name), name).toMatch(/two_step\.own_code\([\s\S]*\n +ask\(body\.code, /);
  }
  expect(asks).toContain("Sending an invitation again and a password reset ask for none, because both go to the address the account already has. A lower role and another department ask for none either (section 5).");
  expect(read(`${PA}/api/schemas.py`)).toContain('ROLES_BY_RANK = ("dept_viewer", "operator", "org_admin", "super_admin")');
  expect(section("### Administrators and their sessions")).toContain("- Lowering a role, changing a department and removing an account ask for no code.");
  for (const name of ["resend_invite", "delete_user", "reset_password"]) {
    expect(body(`${PA}/api/manage/users.py`, name), name).not.toMatch(/step_up|own_code/);
  }
  for (const [file, name] of [["manage/users", "reset_two_step"], ["manage/sign_in_countries", "set_sign_in_countries"],
    ["routes_review", "allow_until"], ["routes_auth", "renew_recovery_codes"], ["routes_auth", "replace_start"]]) {
    expect(body(`${PA}/api/${file}.py`, name), name).toMatch(/step_up\(/);
  }
  // what "This wasn't me" lists of them
  const days = one(`${PA}/accounts/sign_in_watch.py`, /\nMADE_SINCE = timedelta\(days=(\d+)\)/);
  expect(section("### The Security page and \"This wasn't me\"")).toContain(`sign-ins of the last ${days} days made and still stands`);
});

test("the numbers of a sign-in: the password's rounds, a session's ends, the tries and the pauses", () => {
  expect(section("### Passwords")).toContain(`PBKDF2-HMAC-SHA256 with ${number(`${PA}/api/security.py`, "_PBKDF2_ROUNDS").toLocaleString("en-US")} rounds`);
  expect(number(`${PORTAL}/security.py`, "_ROUNDS")).toBe(number(`${PA}/api/security.py`, "_PBKDF2_ROUNDS"));
  for (const sessions of [`${PA}/accounts/sessions.py`, `${PORTAL}/sessions.py`]) {
    expect(section("### Sessions")).toContain(`A session ends ${minutes(sessions, "IDLE")} minutes after its last request and `
      + `${hours(sessions, "ABSOLUTE")} hours after the sign-in at the latest`);
  }
  const mfa = `${PA}/accounts/mfa.py`;
  const text = section("### Two-step sign-in");
  expect([number(mfa, "LOCK_AFTER"), number(mfa, "DAY_AFTER")]).toEqual([10, 30]);
  expect(read(mfa)).toContain("LOCK_FOR = (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=4), timedelta(hours=24))");
  expect(text).toContain("Ten wrong codes within 15 minutes, or thirty within a day, pause the account's code checks");
  expect(text).toMatch(/The first pause lasts 15 minutes\. One that follows [^.]* lasts an hour, the next 4 hours, and then 24 hours each time/);
  expect(text).toContain(`takes ${number(mfa, "TRIES_PER_SIGN_IN")} tries`);
  // the kind of browser alone is compared, never its version (sessions.ua_family)
  expect(section("### New devices, \"This wasn't me\" and the emails")).toContain("compares the kind of browser and of system");
  expect(read(`${PA}/accounts/sessions.py`)).toMatch(/browser and system families only, never\s+versions/);
});

test("the password check: what goes to Have I Been Pwned, and the two switches", () => {
  const text = section("### Passwords");
  for (const app of [PA, PORTAL]) expect(text).toContain(`\`${one(`${app}/accounts/breach.py`, /\nAPI = "([^"]+)"/)}\``);
  expect(read(`${PA}/accounts/breach.py`)).toContain("_ask, digest[:5])");
  expect(text).toContain("Only the first five characters of the password's SHA-1 leave the server");
  expect(text).toContain("`PASSWORD_BREACH_CHECK=local`");
  expect(text).toContain("`PORTAL_PASSWORD_BREACH_CHECK=local`");
  expect(read(`${PORTAL}/config.py`)).toContain('os.getenv("PORTAL_PASSWORD_BREACH_CHECK", "hibp")');
});

test("the stored secrets it lists are every encrypted column of both databases, by table and name", () => {
  // each class of the models with its table and its EncryptedSecret columns (AIKeySecret is one)
  const columns = (path) => read(path).split(/\nclass /).slice(1).flatMap((held) => {
    const table = held.match(/__tablename__ = "(\w+)"/)?.[1];
    return [...held.matchAll(/\n {4}(\w+): Mapped\[[^\]]*\] = mapped_column\((?:EncryptedSecret|AIKeySecret)\b/g)].map((found) => [table, found[1]]);
  });
  const text = section("### Stored secrets");
  const [backend, portal] = [columns(`${PA}/db/models.py`), columns(`${PORTAL}/models.py`)];
  expect(backend.filter(([table]) => table === "tenants")).toHaveLength(6);
  expect([backend.length, portal.length]).toEqual([9, 5]);
  for (const [table, name] of [...backend, ...portal]) {
    const said = table === "tenants" || name === "pending_secret" ? `\`${name}\`` : `\`${table}.${name}\``;
    expect(text, `${table}.${name}`).toContain(said);
  }
  // ... and each .env.example says them in words where it says what the key is for (docs-10); a new column has no words yet
  const inWords = { webhook_secret: "the GoPhish webhook secret", ingest_token: "the beacon token", gophish_api_key: "the GoPhish API key",
    portal_service_token: "the portal service token", entra_client_secret: "the Entra client secret", ldap_bind_password: "the LDAP bind password",
    api_key: "the Claude key", secret: "authenticator key", pending_secret: "authenticator key", pa_service_token: "the service token",
    auth_header_value: "the ticketing header's value", backend_token: "the tokens of the administrators' sessions" };
  for (const [path, held] of [["backend/.env.example", backend], ["portal/.env.example", portal]]) {
    const key = one(path, /\n(# Encrypts [\s\S]*?)\n# (?:PORTAL_)?ENCRYPTION_KEY=/).replace(/^# ?/gm, "");
    for (const [table, name] of held) expect(flat(key), `${path}: ${table}.${name}`).toContain(inWords[name]);
  }
});

test("connections to outside: the lists of hosts, the certificates, the ends of an answer", () => {
  const text = section("### Connections to outside services");
  expect(read(`${PA}/integrations/outbound.py`)).toContain("settings.INTEGRATION_HOST_ALLOWLIST");
  expect(text).toContain("`INTEGRATION_HOST_ALLOWLIST`");
  expect(read(`${PORTAL}/outbound.py`)).toContain("settings.TICKET_HOST_ALLOWLIST");
  expect(text).toContain("`PORTAL_TICKET_HOST_ALLOWLIST`");
  expect(read(`${PA}/integrations/outbound.py`)).toMatch(/if entry == "\*" and not all\(a\.is_global for a in addrs\):\n {12}return False/);
  expect(text).toContain("`*` means any public host");
  // unset, the certificate is checked on every host but this computer
  expect(one(`${PA}/integrations/outbound.py`, /\ndef verify_tls_default\([\s\S]*?\n {4}return (not [^\n]*)/)).toBe("not is_loopback(host_of(url))");
  expect(text).toContain("The certificate of a GoPhish or LDAP server is checked for every host but `localhost`");
  expect(text).toContain(`${number(`${PA}/integrations/outbound.py`, "ANSWER_S")} seconds and 50 MB for GoPhish, Entra and LDAP`);
  expect(read(`${PA}/integrations/outbound.py`)).toContain("\nANSWER_BYTES = 50 * 1024 * 1024\n");
  expect(text).toContain(`${one(`${PORTAL}/ticket.py`, /\nCALL_S = (\d+)\.0/)} seconds for the ticketing system`);
  for (const host of one(`${PA}/integrations/entra.py`, /\n_ALLOWED_HOSTS = \{([^}]*)\}/).match(/[\w.]+\.com/g)) {
    expect(text).toContain(`\`${host}\``);
  }
  expect(read(DOC)).not.toMatch(/do\s+not\s+\(and\s+cannot\)\s+block/);
  // chat 76, G11: one address is held to no list, the portal's own connection; it is said here and among the limits
  expect(body(`${PORTAL}/routes_admin.py`, "_connection_after")).toContain('if u and not u.lower().startswith(("http://", "https://")):');
  expect(body(`${PORTAL}/routes_admin.py`, "_connection_after")).not.toMatch(/check_webhook_url|outbound/);
  expect(body(`${PORTAL}/routes_admin.py`, "update_settings")).toContain('_own_code(db, row, code, at="connection"');
  expect(text).toContain("The portal's own connection to PhishAwareness is checked against no list of hosts.");
  expect(section("### Outside connections")).toContain("The address of the portal's own connection to PhishAwareness is checked for "
    + "`http://` or `https://` only");
});

test("a paused session: an employee's is on record for the email, one in the portal's administrator pages is not (chat 76, G7)", () => {
  expect(body(`${PORTAL}/accounts/networks.py`, "note_pause"))
    .toMatch(/\n {8}if session\.kind == sessions\.EMPLOYEE:\n {12}conn\.execute\(insert\(m\.PortalSignInEvent\)/);
  expect(one(`${PORTAL}/accounts/networks.py`, /\nTRIES = (\d+)/)).toBe("5");
  expect(section("### New devices, networks and browsers")).toContain("A session in the portal's administrator pages is paused too, "
    + "but nobody is emailed about the pause (section 5).");
  expect(section("### New devices, \"This wasn't me\" and the emails")).toContain("hear of it only when five wrong codes end the session.");
});

test("a landing page's address in CORS_ORIGINS: on another domain than the console alone, as the GoPhish guide has it (chat 76, G14)", () => {
  const rule = section("### GoPhish landing pages");
  expect(rule).toContain("Add a landing page's address only when the page is on another domain than the console");
  expect(rule).toContain("Never add one on the console's own host or domain, another port included");
  expect(section("## 6. Production deployment checklist")).toContain("Never one on the console's own host or domain (section 5).");
  expect(flat(read("docs/GoPhish_Integration.md"))).toContain("Never add an address on the console's own host or domain, another port included");
});

test("the egress list of the checklist names every fixed outside host of the code", () => {
  const hosts = [[`${PA}/accounts/breach.py`, "API"], [`${PA}/countries/refresh.py`, "URL"], [`${PA}/countries/lookup.py`, "API"],
    [`${PA}/ai/client.py`, "BASE_URL"], [`${PA}/integrations/entra.py`, "GRAPH"], [`${PA}/integrations/entra.py`, "LOGIN"]]
    .map(([path, name]) => new URL(one(path, new RegExp(`\\n${name} = "(https://[^"]+)"`))).host);
  const list = section("## 6. Production deployment checklist");
  expect(new Set(hosts).size).toBe(6);
  for (const host of hosts) expect(list, host).toContain(`\`${host}\``);
});

test("a setting this document names is one the code reads, and the two examples name every one it reads", () => {
  const code = [`${PA}/config.py`, `${PORTAL}/config.py`, "docker-compose.yml", `${PA}/ai/client.py`].map(read).join("\n");
  const named = new Set([...read(DOC).matchAll(/`([A-Z][A-Z_]{3,})(?:=[^`]*)?`/g)].map((found) => found[1]));
  for (const name of ["GET", "HEAD", "OPTIONS", "ENV"]) named.delete(name);
  // uvicorn's own, which run_api.bat and run_portal.bat hand to it
  expect(read("backend/scripts/api_start.py")).toContain("FORWARDED_ALLOW_IPS");
  named.delete("FORWARDED_ALLOW_IPS");
  expect(named.size).toBeGreaterThan(40);
  expect([...named].filter((name) => !code.includes(name))).toEqual([]);
  // docs-3, docs-8: a setting that stood in no example file was one nobody could know of
  const missing = (app, but) => {
    const files = readdirSync(join(process.cwd(), "..", app, "app"), { recursive: true }).map((name) => String(name).replaceAll("\\", "/"))
      .filter((name) => name.endsWith(".py") && !name.startsWith("tests/"));
    expect(files).toContain("config.py");
    const names = files.flatMap((name) => [...read(`${app}/app/${name}`)
      .matchAll(/(?:getenv|_switch|_optional_bool|environ\.get|environ)[([]\s*"([A-Z_]+)"/g)].map((found) => found[1]));
    return [...new Set(names)].filter((name) => !but.includes(name) && !new RegExp(`^(# )?${name}=`, "m").test(read(`${app}/.env.example`)));
  };
  // left out on purpose: the tests' own switches, ENV (the backend's file has it) and a port no launcher reads
  expect(missing("backend", ["USE_DOTENV"])).toEqual([]);
  expect(missing("portal", ["PORTAL_USE_DOTENV", "ENV", "PORTAL_PORT"])).toEqual([]);
});

test("what every ENV but development turns on, and what asks for production itself", () => {
  const text = section("### Outside a development environment");
  for (const config of [`${PA}/config.py`, `${PORTAL}/config.py`]) {
    const words = one(config, /def is_development\(self\)[\s\S]*?\.strip\(\)\.lower\(\) in \(([^)]*)\)/).match(/\w+/g);
    for (const word of words) expect(text).toContain(`\`${word}\``);
    expect(words).toHaveLength(4);
    expect(read(config)).toContain("return 0 if self.is_development() else 60");
  }
  expect(text).toContain("The `Secure` and `__Host-` cookies, `Strict-Transport-Security` and the missing `/docs` need `production` (or `prod`) itself.");
  for (const security of [`${PA}/api/security.py`, `${PORTAL}/security.py`]) {
    expect(read(security)).toContain('return f"__Host-{name}" if settings.is_production() else name');
  }
  expect(section("### Rate limits")).toContain("a budget of 60 requests a minute for each address");
  expect([number(`${PA}/api/ratelimit.py`, "WIDE_FACTOR"), number(`${PORTAL}/middleware.py`, "WIDE_FACTOR")]).toEqual([10, 10]);
  expect(section("### Rate limits")).toContain("a /64 has the budget of one IPv4 address, and a whole /48 ten times that");
});

test("the limits it admits are the code's: no page for the audit log, addresses in the access log, no account deleted", () => {
  const limits = section("### Administrators and their sessions");
  expect(limits).toContain("The backend's audit log has no page and no export.");
  for (const file of ["routes_dashboard", "routes", "routes_security", "routes_review", "manage/integration", "manage/users"]) {
    expect(read(`${PA}/api/${file}.py`), file).not.toMatch(/@router\.get\("[^"]*audit/);
  }
  expect(limits).toContain("The portal has no button that deletes an account.");
  for (const file of ["routes_admin", "leavers", "remediation"]) expect(read(`${PORTAL}/${file}.py`), file).not.toMatch(/delete\(m\.PortalUser\)|db\.delete\(u/);
  expect(section("### Running a server")).toContain("(`/employees/by-email?email=...`)");
  expect(read(`${PORTAL}/pa_client.py`)).toMatch(/employees\/by-email",\n\s+params=\{"email": email\}/);
  // the beacon says nothing of an id it does not know: only GoPhish's webhook is logged and audited (annex row D18)
  expect(section("### Events from outside")).toContain("says nothing about an unknown one in the log either");
  expect(one(`${PA}/integrations/beacon.py`, /\n {4}if target is None:\n([\s\S]*?)\n {4}else:/)).not.toMatch(/log\.|AuditLog/);
});

test("no sentence of a state that is over: a signed token, a count of September, an audit still to be wired in", () => {
  const text = flat(read(DOC));
  expect(text).not.toMatch(/JWT/);
  expect(text).not.toMatch(/\b\d[\d,]* (?:automated )?tests\b/);           // the counts stand in docs/Evaluation.md, with their date
  expect(section("## 7. Testing and dependency audit")).toContain("`docs/Evaluation.md`, section 5");
  const ci = read(".github/workflows/ci.yml");
  expect([/pip-audit -r requirements\.txt/.test(ci), /npm audit --audit-level=high/.test(ci)]).toEqual([true, true]);
  expect(section("## 7. Testing and dependency audit")).toContain("fails from the level \"high\" on");
  expect(section("## 8. Reporting a weakness")).not.toMatch(/pip-audit|npm audit/);
  expect(text).not.toMatch(/\u2014|Phase \d|\bN\d{3,4}\b|\bFX\d|Gate \d/);
});
