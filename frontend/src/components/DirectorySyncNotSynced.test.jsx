// Phase 8 (chat 56, C15 item 2 - S11's N1816 with the manager's N1827): the directory sync (Entra or on-prem AD) passes
// over the ONE record any of whose texts holds a NUL character (0x00) - no database is given one - and its answer counts
// it as `not_synced`, its own count (S12; "skipped" counts what it counted before: no address, a disabled account never
// added - backend integrations/directory_sync.py). After "Import users" the same words as the GoPhish sync's are said
// where the directory sync's result is said - how many, why, and that the server log says which; nothing new when it
// is 0 or absent (an older server). The answer's shape is checked as a change's is (C-4, N1131, as the GoPhish sync's -
// item 1): of another shape, or no JSON at all, it is said as made - never drawn, never "try again". Only fetch and the
// browser's own "are you sure?" are replaced.
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { fakeServer } from "../test/server.js";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const ENTRA = { configured: true, tenant_id: "contoso.onmicrosoft.com", source: "tenant", ok: true, error: null,
  entra_tenant_id: "contoso.onmicrosoft.com", client_id_set: true, client_secret_set: true };
const LDAP = { configured: true, uri: "ldaps://dc.corp.local", source: "tenant", ok: true, sample_count: 1,
  ldap_uri: "ldaps://dc.corp.local", ldap_base_dn: "DC=corp,DC=local", ldap_bind_dn: "svc@corp.local",
  ldap_user_filter: null, bind_password_set: true };
// the answer as the backend gives it (upsert_roster_from_directory: "total" and its counts), with S12's `not_synced`
const ANSWER = { total: 10, created: 5, updated: 3, skipped: 1, renamed: 0, reactivated: 0, deactivated: 0,
  conflicts: 0, not_synced: 1 };
const IMPORTED = "Imported: 5 new, 3 updated, 1 skipped (of 10).";
const RECOMPUTE = "Recompute to score new hires.";
const WHY = "a text of theirs in the directory holds a NUL character (0x00) or is too long, so it cannot be stored. "
  + "The server log says which.";
const UNREAD = "Imported, but the server's answer could not be read - import again to see what was imported and what "
  + "was not.";

// "Import users" pressed for `source` ("entra" or "ldap"), its answer `answer` (or a proxy's page: a 200 that is no
// JSON); waits until the import is done (the button is "Import users" again, no longer busy)
async function importUsers(answer, { source = "entra", page = false } = {}) {
  vi.stubGlobal("confirm", () => true);
  const SYNC = `${M}/integration/${source}/sync`;
  const server = fakeServer({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
    [`GET ${M}/integration/ldap/status`]: { body: LDAP }, [`POST ${SYNC}`]: { body: answer } });
  if (page) {
    const fake = globalThis.fetch;
    vi.stubGlobal("fetch", async (url, opts = {}) => (
      (opts.method || "GET").toUpperCase() === "POST" && new URL(String(url), "http://console.test").pathname === SYNC
        ? new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } })
        : fake(url, opts)));
  }
  render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
  const user = userEvent.setup();
  await screen.findByText(/^connected - directory reachable/);
  if (source === "ldap") {
    await user.click(screen.getByRole("button", { name: "On-prem AD (LDAP)" }));
    await screen.findByText(/^bound - directory reachable/);
  }
  const [line] = screen.getAllByRole("status");          // the panel's one status line, there from the start
  const [alert] = screen.getAllByRole("alert");
  await user.click(screen.getByRole("button", { name: "Import users" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Import users" })).not.toHaveAttribute("aria-disabled"));
  return { server, line, alert, sent: () => server.sent(`POST ${SYNC}`) };
}

describe("what the directory sync could not sync is said where its result is said (N1816, N1827)", () => {
  test.each([["Entra", "entra"], ["on-prem AD", "ldap"]])(
    "%s: after what was imported, before the Recompute - how many, why, and where to look", async (_, source) => {
      const { line, alert, sent } = await importUsers(ANSWER, { source });
      expect(sent()).toHaveLength(1);
      expect(line.textContent).toBe(`${IMPORTED} Not synced: 1 user(s) - ${WHY} ${RECOMPUTE}`);
      expect(alert.textContent).toBe("");
    });

  test("several: the count as it came", async () => {
    const { line } = await importUsers({ ...ANSWER, total: 12, not_synced: 3 });
    expect(line.textContent).toBe(`Imported: 5 new, 3 updated, 1 skipped (of 12). Not synced: 3 user(s) - ${WHY} `
      + RECOMPUTE);
  });

  test("0: the line as before, nothing new", async () => {
    const { line } = await importUsers({ ...ANSWER, not_synced: 0 });
    expect(line.textContent).toBe(`${IMPORTED} ${RECOMPUTE}`);
  });

  test("an older server sends no such count: the line as before, nothing new", async () => {
    const { not_synced: _n, ...older } = ANSWER;
    const { line } = await importUsers(older);
    expect(line.textContent).toBe(`${IMPORTED} ${RECOMPUTE}`);
  });
});

describe("the directory sync's answer is checked as a change's is (C-4, N1131): one it cannot read is said as made", () => {
  const OTHER = [
    ["the count not synced as text", { ...ANSWER, not_synced: "1" }],
    ["the count not synced below 0", { ...ANSWER, not_synced: -1 }],
    ["the count not synced not whole", { ...ANSWER, not_synced: 0.5 }],
    ["the new ones as text", { ...ANSWER, created: "5" }],
    ["the updated ones left out", (({ updated: _u, ...rest }) => rest)(ANSWER)],
    ["the skipped ones below 0", { ...ANSWER, skipped: -1 }],
    ["the total as null", { ...ANSWER, total: null }],
    ["a list", [ANSWER]],
    ["nothing (null)", null],
  ];
  test.each(OTHER)("%s: said as made in the status line - nothing drawn from it", async (_, answer) => {
    const { line, alert } = await importUsers(answer);
    expect(line.textContent).toBe(UNREAD);
    expect(alert.textContent).toBe("");
  });

  test("on-prem AD's answer is checked too", async () => {
    const { line } = await importUsers({ ...ANSWER, not_synced: "1" }, { source: "ldap" });
    expect(line.textContent).toBe(UNREAD);
  });

  test.each([["Entra", "entra"], ["on-prem AD", "ldap"]])(
    "%s: an answer that is no JSON (a proxy's page) - said as made, never \"try again\"", async (_, source) => {
      const { line, alert } = await importUsers(ANSWER, { source, page: true });
      expect(line.textContent).toBe(UNREAD);
      expect(alert.textContent).toBe("");
    });

  test("a refusal made nothing: said in the alert as before - never as made", async () => {
    vi.stubGlobal("confirm", () => true);
    fakeServer({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
      [`POST ${M}/integration/entra/sync`]: { status: 502, body: { detail: "Entra: the directory refused it." } } });
    render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^connected - directory reachable/);
    const [line] = screen.getAllByRole("status");
    const [alert] = screen.getAllByRole("alert");
    await user.click(screen.getByRole("button", { name: "Import users" }));
    await waitFor(() => expect(alert.textContent).toBe("Entra: the directory refused it."));
    expect(line.textContent).toBe("");
  });
});
