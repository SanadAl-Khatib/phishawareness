// Phase 11a: docs/lure_tier_definitions.md said that an operator refines a synced campaign's tier in Manage, that every
// "mixed" campaign draws a vector for each of its people, and that a job title counts in the organisation risk. Manage
// only shows a campaign's tier, only the synthetic sample draws a vector, and the organisation risk reads the seniority.
// Each sentence that says so now is held here to the code. The document is read as a file, its lines joined.
import { expect, test } from "vitest";
import { flat, one, part, read } from "./test/documents.js";

const TIERS = "docs/lure_tier_definitions.md";
const setting = () => part(TIERS, "## 5. Setting the tier in the platform");

test("Manage chooses the tier and the vector for a new campaign, and only shows them afterwards", () => {
  const manage = flat(read("frontend/src/components/ManageCampaigns.jsx"));
  expect(manage).toContain('"+ New campaign"');
  // the two selects are the new campaign's form; the list draws both as text
  expect(manage.match(/onChange=\{\(e\) => setForm\(\{ \.\.\.form, (?:tier|attack_vector): e\.target\.value \}\)\}/g)).toHaveLength(2);
  expect(manage).toContain('<td className="mono">T{c.tier}</td>');
  expect(manage).not.toMatch(/updateCampaign\([^)]*(?:tier|attack_vector)/);
  const text = setting();
  expect(text).toContain("The list shows them afterwards but has no control to change them.");
  expect(text).toContain("`PATCH /api/v1/tenants/{tenant_id}/manage/campaigns/{campaign_id}`");
  expect(read("backend/app/api/manage/__init__.py")).toContain('APIRouter(prefix="/api/v1/tenants/{tenant_id}/manage"');
  const patch = one("backend/app/api/manage/campaigns.py",
    /\n@router\.patch\("\/campaigns\/\{campaign_id\}"[^\n]*\)\n([\s\S]*?)\n\n\n/);
  expect(patch).toContain("c.tier = body.tier");
  expect(patch).toContain("c.attack_vector = m.AttackVector(body.attack_vector)");
  // a local run's never change
  expect(patch).toContain("refuse_edit(db, c, status=body.status, tier=body.tier, vector=body.attack_vector,");
  expect(text).toContain("For a local run, choose both when you make it on the **Simulations** page. They never change");
});

test("a campaign that a sync brings in: the tier and the vector it starts with", () => {
  const [, tier, vector] = read("backend/app/integrations/gophish_sync.py")
    .match(/ camp = m\.Campaign\([\s\S]{0,300}?\btier=(\d),\s*attack_vector=m\.AttackVector\.(\w+),/);
  expect(setting()).toContain(`comes in with **Sync now** gets Tier ${tier} and \`${vector}\`.`);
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
