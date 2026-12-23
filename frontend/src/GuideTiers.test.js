// Phase 11a: docs/lure_tier_definitions.md said that an operator refines a synced campaign's tier in Manage, that every
// "mixed" campaign draws a vector for each of its people, and that a job title counts in the organisation risk. Manage
// only showed a campaign's tier then - since the gate of 23 December 2026 its Edit corrects it (N3942) -, only the
// synthetic sample draws a vector, and the organisation risk reads the seniority.
// Each sentence that says so now is held here to the code. The document is read as a file, its lines joined.
import { expect, test } from "vitest";
import { flat, one, part, read } from "./test/documents.js";

const TIERS = "docs/lure_tier_definitions.md";
const setting = () => part(TIERS, "## 5. Setting the tier in the platform");

test("Manage chooses the tier and the vector for a new campaign, and its Edit corrects them afterwards", () => {
  const manage = flat(read("frontend/src/components/ManageCampaigns.jsx"));
  expect(manage).toContain('"+ New campaign"');
  // the two selects are the new campaign's form; the list draws both as text, and Edit opens the form of the two
  expect(manage.match(/onChange=\{\(e\) => setForm\(\{ \.\.\.form, (?:tier|attack_vector): e\.target\.value \}\)\}/g)).toHaveLength(2);
  expect(manage).toContain('<td className="mono">T{c.tier}</td>');
  expect(manage).toMatch(/\{!c\.local_run && \( <button [^{]*\{[^}]*\}[^{]*\{`\$\{ids\}-c-\$\{c\.id\}`\} onClick=\{\(\) => edit\(c\)\}>Edit<\/button>/);
  const edit = read("frontend/src/components/EditCampaign.jsx");
  expect([...edit.matchAll(/change\.(\w+) = /g)].map(([, field]) => field)).toEqual(["tier", "attack_vector"]);
  expect(edit).toContain("await updateCampaign(tenantId, campaign.id, change);");
  const text = setting();
  expect(text).toContain("**Edit** in the campaign's row changes them later.");
  expect(text).toContain("`PATCH /api/v1/tenants/{tenant_id}/manage/campaigns/{campaign_id}`");
  expect(read("backend/app/api/manage/__init__.py")).toContain('APIRouter(prefix="/api/v1/tenants/{tenant_id}/manage"');
  const patch = one("backend/app/api/manage/campaigns.py",
    /\n@router\.patch\("\/campaigns\/\{campaign_id\}"[^\n]*\)\n([\s\S]*?)\n\n\n/);
  expect(patch).toContain("c.tier = body.tier");
  expect(patch).toContain("c.attack_vector = m.AttackVector(body.attack_vector)");
  // ... for a person signed in alone: no service token opens it (chat 76, G75)
  expect(text).toContain("A service token cannot change them");
  expect(text).toContain("refuses every service token.");
  expect(patch).toContain("Depends(_MANAGE)");
  expect(read("backend/app/api/manage/common.py")).toContain('_MANAGE = require_roles("org_admin", "operator")');
  const security = read("backend/app/api/security.py");
  expect(security).toMatch(/\ndef require_roles\([\s\S]{0,260}?def _dep\(user: CurrentUser = Depends\(get_current_user\)\)/);
  expect(security).toMatch(/if not by_cookie and service_tokens\.looks_like\(token\):\n\s+raise HTTPException\(status\.HTTP_403_FORBIDDEN, SERVICE_TOKEN_REFUSED\)/);
  // a local run's never change
  expect(patch).toContain("refuse_edit(db, c, status=body.status, tier=body.tier, vector=body.attack_vector,");
  expect(text).toContain("For a local run, choose both when you make it on the **Simulations** page. They never change");
  // what they move: the tier the scores, the vector the penetration ratio alone (test_campaign_tier_corrected.py)
  expect(text).toContain("The scores use the campaign's tier as it is at the recompute. The vector counts in no score, only "
    + "in the penetration ratio (section 4).");
});

test("a campaign that a sync brings in: the tier and the vector it starts with", () => {
  const [, tier, vector] = read("backend/app/integrations/gophish_sync.py")
    .match(/ camp = m\.Campaign\([\s\S]{0,300}?\btier=(\d),\s*attack_vector=m\.AttackVector\.(\w+),/);
  expect(setting()).toContain(`comes in with **Sync now** gets Tier ${tier} and \`${vector}\`. Correct them with **Edit**; the next sync keeps what you chose.`);
  // one made here first, with its GoPhish number, is found and keeps its own (chat 76, G75)
  expect(setting()).toContain("**Sync now** then finds it and keeps them.");
  expect(read("backend/app/integrations/gophish_sync.py"))
    .toMatch(/ camp = linked_campaign\(db, tenant_id, ext\)\n[\s\S]{0,400}? if camp is None:\n[\s\S]{0,300}? camp = m\.Campaign\(/);
});

test("a mixed campaign: only the sample's people have a vector of their own; a real one is scored as one vector", () => {
  const scored = one("backend/app/integrations/recipients.py", /\ndef concrete_vector\(([\s\S]*?)\n\n\n/)
    .match(/return m\.AttackVector\.(\w+) if v == m\.AttackVector\.mixed else v/)[1];
  const row = one(TIERS, /\n(\| `mixed` \|[^\n]*)\n/);
  expect(row).toContain("Only in the synthetic sample data");
  expect(row).toContain(`A real campaign that is set to \`mixed\` is scored as \`${scored}\`.`);
  const create = one("backend/app/api/manage/campaigns.py", /\ndef create_campaign\(([\s\S]*?)\n\n\n/);
  expect(create).toMatch(/if body\.external_ref and is_mixed\(body\.attack_vector\):\n +raise HTTPException\(422, MIXED_GOPHISH_ERROR\)/);
  expect(setting()).toContain("A campaign with a GoPhish number cannot be set to `mixed`");
});

test("Tier 3 without a manager on file, and what the organisation risk reads", () => {
  const [, lower] = read("backend/app/integrations/recipients.py")
    .match(/\n {4}return (\d) if tier == 3 and not employee\.manager_email else tier\n/);
  expect(setting()).toContain(`A Tier 3 campaign is therefore scored as Tier ${lower} for a person with no manager on file.`);
  expect(read("backend/app/scoring/engine.py")).toMatch(/role_sensitivity = C\.ROLE_SENSITIVITY\.get\(\s*seniority_level or ""/);
  expect(part(TIERS, "## 6. Calibration"))
    .toContain("A person's seniority does not touch their HRS; it counts only in the separate organisation risk.");
});
