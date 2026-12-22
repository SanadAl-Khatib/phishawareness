"""
Management API - the operator/admin control surface.

Turns the platform from a read-only dashboard into something an org can
actually run: create and manage campaigns, maintain the employee roster
(including CSV import), and provision console users. All endpoints are
authenticated, tenant-scoped, role-gated, and audit-logged.

Role model:
  * campaigns, roster : operator + org_admin  (+ super_admin)
  * users             : org_admin             (+ super_admin)
  * CSV export        : any role (a departmental viewer's export is scoped
                        to their department)

Nothing here writes or sends a simulated email, or clones a page. A campaign
is a metadata record: it links to an external simulator (e.g. GoPhish) via
`external_ref`, or it is a local run (Phase 9c), which api/sim_runs.py makes,
drafts, sends and ends - this package lists it, renames it and deletes it,
and refuses the rest (api/sim_guards.py). No page of ours
sends what a target types, and an event's metadata with a credential's name is
refused (api/schemas.py).

Layout (one router, mounted at /api/v1/tenants/{tenant_id}/manage):
  campaigns.py        campaign records
  roster.py           employees, CSV import, risk-score CSV export
  users.py            console accounts
  integration.py      webhook/beacon wiring, secret rotation, event health
  scoring_settings.py the tenant's scoring model override
  gophish.py          GoPhish connection, sync and campaign lifecycle
  directory.py        Entra ID / LDAP roster import
  service_tokens.py   the organisation's scripts' tokens (Phase 6a-1)
  sign_in_countries.py the organisation's trusted countries (Phase 7b)
  common.py           role gates, audit helper, tenant checks
"""

from fastapi import APIRouter

from app.api.manage import (
    campaigns,
    directory,
    gophish,
    integration,
    roster,
    scoring_settings,
    service_tokens,
    sign_in_countries,
    users,
)
from app.api.manage.gophish import check_gophish_link

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}/manage", tags=["manage"])
for _module in (campaigns, roster, users, integration, scoring_settings, gophish, directory,
                service_tokens, sign_in_countries):
    router.include_router(_module.router)

__all__ = ["router", "check_gophish_link"]
