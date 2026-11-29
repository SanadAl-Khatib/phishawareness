import React, { useEffect } from "react";
import { useSettings } from "../hooks.js";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";
import ManageUsers from "./ManageUsers.jsx";
import Integration from "./Integration.jsx";
import ManageSettings from "./ManageSettings.jsx";

export default function Manage({ tenantId, role, email, settings: given, onSettings }) {
  const isAdmin = role === "org_admin" || role === "super_admin";
  // the tab: App's - Manage's address keeps it (R1d), Campaigns, the first, left out - or its own, drawn alone
  const [settings, setSettings] = useSettings(given, onSettings);
  const has = (id) => id !== "users" || isAdmin;         // Users is an administrator's
  const sub = settings.tab && has(settings.tab) ? settings.tab : "campaigns";
  // a tab the address names that this person does not have is dropped from it, in place
  const unoffered = Boolean(settings.tab) && !has(settings.tab);
  useEffect(() => { if (unoffered) setSettings({}); }, [unoffered, setSettings]);

  // the open one is said, not only drawn (Phase 8, S11: his underlined tabs) - as the console's own tabs say it
  const tab = (id, label) => (
    <button className={`admin-tab ${sub === id ? "active" : ""}`} aria-current={sub === id ? "true" : undefined}
            onClick={() => setSettings(id === "campaigns" ? {} : { tab: id })}>{label}</button>
  );
  return (
    <div className="fade-in">
      <div className="admin-tabs">
        {tab("campaigns", "Campaigns")}
        {tab("roster", "Employees")}
        {isAdmin && tab("users", "Users")}
        {tab("integration", "Integration")}
        {tab("settings", "Settings")}
      </div>

      {sub === "campaigns" && <ManageCampaigns tenantId={tenantId} />}
      {sub === "roster" && <ManageRoster tenantId={tenantId} />}
      {sub === "users" && isAdmin && <ManageUsers tenantId={tenantId} currentEmail={email} role={role} />}
      {sub === "integration" && <Integration tenantId={tenantId} role={role} />}
      {sub === "settings" && <ManageSettings tenantId={tenantId} role={role} />}
    </div>
  );
}
