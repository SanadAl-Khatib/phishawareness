-- Schema built by the create_all startup of main (cb5707f), postgresql.
-- Frozen test fixture: never regenerate from today's models.

CREATE TABLE audit_log (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36),
	actor VARCHAR(200),
	action VARCHAR(200) NOT NULL,
	detail JSON,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX ix_audit_log_tenant_id ON audit_log (tenant_id);

CREATE TABLE tenants (
	id VARCHAR(36) NOT NULL,
	name VARCHAR(200) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	webhook_secret TEXT,
	ingest_token TEXT,
	hrs_aggregation VARCHAR(16),
	hrs_blend_alpha FLOAT,
	gophish_base_url VARCHAR(300),
	gophish_api_key TEXT,
	gophish_verify_tls BOOLEAN,
	portal_service_token TEXT,
	entra_tenant_id VARCHAR(100),
	entra_client_id VARCHAR(100),
	entra_client_secret TEXT,
	ldap_uri VARCHAR(200),
	ldap_bind_dn VARCHAR(300),
	ldap_bind_password TEXT,
	ldap_base_dn VARCHAR(300),
	ldap_user_filter VARCHAR(400),
	PRIMARY KEY (id)
);

CREATE TABLE campaigns (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	name VARCHAR(200) NOT NULL,
	tier INTEGER NOT NULL,
	attack_vector VARCHAR(30) NOT NULL,
	status VARCHAR(20) NOT NULL,
	external_ref VARCHAR(120),
	scheduled_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_campaigns_external_ref ON campaigns (external_ref);

CREATE INDEX ix_campaigns_tenant_id ON campaigns (tenant_id);

CREATE TABLE company_events (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	title VARCHAR(200) NOT NULL,
	description TEXT,
	event_date TIMESTAMP WITH TIME ZONE,
	tags JSON,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_company_events_tenant_id ON company_events (tenant_id);

CREATE TABLE company_profiles (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	org_name VARCHAR(200) NOT NULL,
	industry VARCHAR(120) NOT NULL,
	sending_domain VARCHAR(200) NOT NULL,
	locale VARCHAR(20) NOT NULL,
	logo_url VARCHAR(500),
	brand_color VARCHAR(20),
	footer_style TEXT,
	key_contacts JSON,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_company_profiles_tenant_id ON company_profiles (tenant_id);

CREATE TABLE employees (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	full_name VARCHAR(200) NOT NULL,
	email VARCHAR(200) NOT NULL,
	department VARCHAR(120) NOT NULL,
	job_title VARCHAR(160) NOT NULL,
	manager_email VARCHAR(200),
	seniority_level VARCHAR(20),
	office_location VARCHAR(160),
	start_date TIMESTAMP WITH TIME ZONE,
	primary_tools VARCHAR(300),
	current_projects TEXT,
	phone VARCHAR(50),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	risk_floor FLOAT,
	needs_inperson_awareness BOOLEAN NOT NULL,
	inperson_reason VARCHAR(300),
	inperson_since TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_employees_email ON employees (email);

CREATE INDEX ix_employees_tenant_id ON employees (tenant_id);

CREATE TABLE users (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36),
	email VARCHAR(200) NOT NULL,
	password_hash VARCHAR(255) NOT NULL,
	role VARCHAR(20) NOT NULL,
	department_scope VARCHAR(120),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id),
	UNIQUE (email)
);

CREATE INDEX ix_users_tenant_id ON users (tenant_id);

CREATE TABLE campaign_scores (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	campaign_id VARCHAR(36) NOT NULL,
	employee_id VARCHAR(36) NOT NULL,
	compromise_depth FLOAT NOT NULL,
	campaign_risk_severity FLOAT NOT NULL,
	campaign_risk_susceptibility FLOAT NOT NULL,
	penetration_ratio FLOAT NOT NULL,
	reported BOOLEAN NOT NULL,
	breached BOOLEAN NOT NULL,
	reasons JSON,
	computed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id),
	FOREIGN KEY(campaign_id) REFERENCES campaigns (id),
	FOREIGN KEY(employee_id) REFERENCES employees (id)
);

CREATE INDEX ix_campaign_scores_campaign_id ON campaign_scores (campaign_id);

CREATE INDEX ix_campaign_scores_employee_id ON campaign_scores (employee_id);

CREATE INDEX ix_campaign_scores_tenant_id ON campaign_scores (tenant_id);

CREATE TABLE campaign_targets (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	campaign_id VARCHAR(36) NOT NULL,
	employee_id VARCHAR(36) NOT NULL,
	assigned_vector VARCHAR(30) NOT NULL,
	effective_tier INTEGER NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id),
	FOREIGN KEY(campaign_id) REFERENCES campaigns (id),
	FOREIGN KEY(employee_id) REFERENCES employees (id)
);

CREATE INDEX ix_campaign_targets_campaign_id ON campaign_targets (campaign_id);

CREATE INDEX ix_campaign_targets_employee_id ON campaign_targets (employee_id);

CREATE INDEX ix_campaign_targets_tenant_id ON campaign_targets (tenant_id);

CREATE TABLE employee_scores (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	employee_id VARCHAR(36) NOT NULL,
	hrs FLOAT NOT NULL,
	hrs_band VARCHAR(20) NOT NULL,
	susceptibility_index FLOAT NOT NULL,
	org_risk FLOAT NOT NULL,
	campaigns_scored INTEGER NOT NULL,
	summary TEXT,
	computed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id),
	FOREIGN KEY(employee_id) REFERENCES employees (id)
);

CREATE INDEX ix_employee_scores_employee_id ON employee_scores (employee_id);

CREATE INDEX ix_employee_scores_tenant_id ON employee_scores (tenant_id);

CREATE TABLE interaction_events (
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	campaign_id VARCHAR(36) NOT NULL,
	employee_id VARCHAR(36) NOT NULL,
	event_type VARCHAR(30) NOT NULL,
	value FLOAT,
	breached BOOLEAN,
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
	event_metadata JSON,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id),
	FOREIGN KEY(campaign_id) REFERENCES campaigns (id),
	FOREIGN KEY(employee_id) REFERENCES employees (id)
);

CREATE INDEX ix_interaction_events_campaign_id ON interaction_events (campaign_id);

CREATE INDEX ix_interaction_events_employee_id ON interaction_events (employee_id);

CREATE INDEX ix_interaction_events_tenant_id ON interaction_events (tenant_id);
