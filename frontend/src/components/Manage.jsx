import React, { useState } from "react";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";
import ManageUsers from "./ManageUsers.jsx";
import Integration from "./Integration.jsx";
import ManageSettings from "./ManageSettings.jsx";

export default function Manage({ tenantId, role, email }) {
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [sub, setSub] = useState("campaigns");

  // the open one is said, not only drawn (Phase 8, S11: his underlined tabs) - as the console's own tabs say it
  const tab = (id, label) => (
    <button className={`admin-tab ${sub === id ? "active" : ""}`} aria-current={sub === id ? "true" : undefined}
            onClick={() => setSub(id)}>{label}</button>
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
