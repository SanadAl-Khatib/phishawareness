"""The schema at LEGACY_BASELINE, frozen (Phase 4 closing review).

A database built by the old create_all startup (no alembic_version) is
converted once: the tables it lacks are created from THESE definitions, the
frozen ensure_* helpers (app.db.maintenance) bring the rest up to date, and
only a database that then matches this schema exactly is stamped
LEGACY_BASELINE. Creating the missing tables from today's models instead
would give them columns a later migration adds again ("duplicate column").

Never edit this module to follow a model change - schema changes go in a
migration. A test checks it against `alembic upgrade LEGACY_BASELINE`.
"""
from __future__ import annotations

import sqlalchemy as sa

LEGACY_BASELINE = "b4c5d6e7f8a9"

metadata = sa.MetaData()

_ATTACK_VECTOR = ("link_only", "credential_harvest", "attachment_download", "chatbot", "mixed")


def _ts(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


sa.Table(
    "tenants", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("name", sa.String(length=200), nullable=False),
    _ts("created_at", nullable=False),
    sa.Column("webhook_secret", sa.Text(), nullable=True),
    sa.Column("ingest_token", sa.Text(), nullable=True),
    sa.Column("hrs_aggregation", sa.String(length=16), nullable=True),
    sa.Column("hrs_blend_alpha", sa.Float(), nullable=True),
    sa.Column("gophish_base_url", sa.String(length=300), nullable=True),
    sa.Column("gophish_api_key", sa.Text(), nullable=True),
    sa.Column("gophish_verify_tls", sa.Boolean(), nullable=True),
    sa.Column("portal_service_token", sa.Text(), nullable=True),
    sa.Column("entra_tenant_id", sa.String(length=100), nullable=True),
    sa.Column("entra_client_id", sa.String(length=100), nullable=True),
    sa.Column("entra_client_secret", sa.Text(), nullable=True),
    sa.Column("ldap_uri", sa.String(length=200), nullable=True),
    sa.Column("ldap_bind_dn", sa.String(length=300), nullable=True),
    sa.Column("ldap_bind_password", sa.Text(), nullable=True),
    sa.Column("ldap_base_dn", sa.String(length=300), nullable=True),
    sa.Column("ldap_user_filter", sa.String(length=400), nullable=True),
    sa.PrimaryKeyConstraint("id"),
)

sa.Table(
    "audit_log", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=True),
    sa.Column("actor", sa.String(length=200), nullable=True),
    sa.Column("action", sa.String(length=200), nullable=False),
    sa.Column("detail", sa.JSON(), nullable=True),
    _ts("created_at", nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_audit_log_tenant_id_tenants"),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_audit_log_tenant_id", "tenant_id"),
)

sa.Table(
    "beacon_pending", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("gophish_rid", sa.String(length=64), nullable=False),
    sa.Column("events", sa.JSON(), nullable=False),
    _ts("received_at", nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_beacon_pending_tenant_received", "tenant_id", "received_at"),
    sa.Index("ix_beacon_pending_tenant_rid", "tenant_id", "gophish_rid"),
)

sa.Table(
    "campaigns", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("name", sa.String(length=200), nullable=False),
    sa.Column("tier", sa.Integer(), nullable=False),
    sa.Column("attack_vector", sa.Enum(*_ATTACK_VECTOR, name="attackvector", native_enum=False,
                                       length=30), nullable=False),
    sa.Column("status", sa.Enum("draft", "scheduled", "running", "completed", "halted",
                                name="campaignstatus", native_enum=False, length=20),
              nullable=False),
    sa.Column("external_ref", sa.String(length=120), nullable=True),
    _ts("scheduled_at"),
    _ts("created_at", nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_campaigns_external_ref", "external_ref"),
    sa.Index("ix_campaigns_tenant_external_ref", "tenant_id", "external_ref"),
)

sa.Table(
    "company_events", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("title", sa.String(length=200), nullable=False),
    sa.Column("description", sa.Text(), nullable=True),
    _ts("event_date"),
    sa.Column("tags", sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_company_events_tenant_id", "tenant_id"),
)

sa.Table(
    "company_profiles", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("org_name", sa.String(length=200), nullable=False),
    sa.Column("industry", sa.String(length=120), nullable=False),
    sa.Column("sending_domain", sa.String(length=200), nullable=False),
    sa.Column("locale", sa.String(length=20), nullable=False),
    sa.Column("logo_url", sa.String(length=500), nullable=True),
    sa.Column("brand_color", sa.String(length=20), nullable=True),
    sa.Column("footer_style", sa.Text(), nullable=True),
    sa.Column("key_contacts", sa.JSON(), nullable=True),
    _ts("created_at", nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_company_profiles_tenant_id", "tenant_id"),
)

sa.Table(
    "employees", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("full_name", sa.String(length=200), nullable=False),
    sa.Column("email", sa.String(length=200), nullable=False),
    sa.Column("department", sa.String(length=120), nullable=False),
    sa.Column("job_title", sa.String(length=160), nullable=False),
    sa.Column("manager_email", sa.String(length=200), nullable=True),
    sa.Column("seniority_level", sa.Enum("Staff", "Manager", "Director", "Exec",
                                         name="senioritylevel", native_enum=False, length=20),
              nullable=True),
    sa.Column("office_location", sa.String(length=160), nullable=True),
    _ts("start_date"),
    sa.Column("primary_tools", sa.String(length=300), nullable=True),
    sa.Column("current_projects", sa.Text(), nullable=True),
    sa.Column("phone", sa.String(length=50), nullable=True),
    _ts("created_at", nullable=False),
    sa.Column("risk_floor", sa.Float(), nullable=True),
    # server default: as migration c3d4e5f6a7b8 adds it (the model has none)
    sa.Column("needs_inperson_awareness", sa.Boolean(), server_default=sa.false(),
              nullable=False),
    sa.Column("directory_id", sa.String(length=100), nullable=True),
    sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False),
    _ts("deactivated_at"),
    sa.Column("inperson_reason", sa.String(length=300), nullable=True),
    _ts("inperson_since"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_employees_email", "email"),
    sa.Index("uq_employees_tenant_directory_id", "tenant_id", "directory_id", unique=True),
    sa.Index("uq_employees_tenant_email", "tenant_id", "email", unique=True),
)

sa.Table(
    "users", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=True),
    sa.Column("email", sa.String(length=200), nullable=False),
    sa.Column("password_hash", sa.String(length=255), nullable=False),
    sa.Column("role", sa.Enum("super_admin", "org_admin", "operator", "dept_viewer",
                              name="userrole", native_enum=False, length=20), nullable=False),
    sa.Column("department_scope", sa.String(length=120), nullable=True),
    _ts("created_at", nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("email"),
    sa.Index("ix_users_tenant_id", "tenant_id"),
)

sa.Table(
    "campaign_scores", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("campaign_id", sa.String(length=36), nullable=False),
    sa.Column("employee_id", sa.String(length=36), nullable=False),
    sa.Column("compromise_depth", sa.Float(), nullable=False),
    sa.Column("campaign_risk_severity", sa.Float(), nullable=False),
    sa.Column("campaign_risk_susceptibility", sa.Float(), nullable=False),
    sa.Column("penetration_ratio", sa.Float(), nullable=False),
    sa.Column("reported", sa.Boolean(), nullable=False),
    sa.Column("breached", sa.Boolean(), nullable=False),
    sa.Column("reasons", sa.JSON(), nullable=True),
    _ts("computed_at", nullable=False),
    sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"]),
    sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_campaign_scores_employee_id", "employee_id"),
    sa.Index("ix_campaign_scores_tenant_id", "tenant_id"),
    sa.Index("uq_campaign_scores_campaign_employee", "campaign_id", "employee_id", unique=True),
)

sa.Table(
    "campaign_targets", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("campaign_id", sa.String(length=36), nullable=False),
    sa.Column("employee_id", sa.String(length=36), nullable=False),
    sa.Column("assigned_vector", sa.Enum(*_ATTACK_VECTOR, name="attackvector", native_enum=False,
                                         length=30), nullable=False),
    sa.Column("effective_tier", sa.Integer(), nullable=False),
    sa.Column("gophish_rid", sa.String(length=64), nullable=True),
    sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"]),
    sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_campaign_targets_employee_id", "employee_id"),
    sa.Index("uq_campaign_targets_campaign_employee", "campaign_id", "employee_id", unique=True),
    sa.Index("uq_campaign_targets_tenant_rid", "tenant_id", "gophish_rid", unique=True),
)

sa.Table(
    "employee_scores", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("employee_id", sa.String(length=36), nullable=False),
    sa.Column("hrs", sa.Float(), nullable=False),
    sa.Column("hrs_band", sa.String(length=20), nullable=False),
    sa.Column("susceptibility_index", sa.Float(), nullable=False),
    sa.Column("org_risk", sa.Float(), nullable=False),
    sa.Column("campaigns_scored", sa.Integer(), nullable=False),
    sa.Column("summary", sa.Text(), nullable=True),
    _ts("computed_at", nullable=False),
    sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_employee_scores_employee_id", "employee_id"),
    sa.Index("uq_employee_scores_tenant_employee", "tenant_id", "employee_id", unique=True),
)

sa.Table(
    "interaction_events", metadata,
    sa.Column("id", sa.String(length=36), nullable=False),
    sa.Column("tenant_id", sa.String(length=36), nullable=False),
    sa.Column("campaign_id", sa.String(length=36), nullable=False),
    sa.Column("employee_id", sa.String(length=36), nullable=False),
    sa.Column("event_type", sa.Enum("opened", "clicked", "dwell", "field_focus", "typed_no_submit",
                                    "submitted", "download", "chatbot_turn", "chatbot_disclosure",
                                    "reported", name="eventtype", native_enum=False, length=30),
              nullable=False),
    sa.Column("value", sa.Float(), nullable=True),
    sa.Column("breached", sa.Boolean(), nullable=True),
    _ts("occurred_at", nullable=False),
    sa.Column("event_metadata", sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"]),
    sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    sa.PrimaryKeyConstraint("id"),
    sa.Index("ix_interaction_events_dedupe", "campaign_id", "employee_id", "event_type",
             "occurred_at"),
    sa.Index("ix_interaction_events_employee_id", "employee_id"),
    sa.Index("ix_interaction_events_tenant_id", "tenant_id"),
)

LEGACY_TABLES = tuple(metadata.tables)


def differences(conn) -> list:
    """What still differs between the database on `conn` and this schema, in
    Alembic's autogenerate terms (the same comparison `alembic check` makes).
    Tables outside this schema are not looked at."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    def only_legacy(obj, name, type_, reflected, compare_to):
        return type_ != "table" or name in metadata.tables

    ctx = MigrationContext.configure(conn, opts={"include_object": only_legacy})
    return compare_metadata(ctx, metadata)


def blocking(diffs: list) -> tuple[list, list]:
    """(missing or changed, extra): what the database lacks or has
    differently blocks the stamp - a later migration builds on it. What it
    has in addition (an operator's own index, say) is only reported."""
    stop, extra = [], []
    for d in diffs:
        op = (d[0][0] if isinstance(d, list) else d[0])     # modify_* come as lists
        (extra if op.startswith("remove_") else stop).append(d)
    return stop, extra
