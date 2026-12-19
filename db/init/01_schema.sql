-- Schema for the GAS Coaching Pathway Tracker (PRD section 9.2)
-- shortcut: runs once on a fresh volume via docker-entrypoint-initdb.d; add a migration tool (R1) when the schema changes after go-live.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE SCHEMA raw;
CREATE SCHEMA core;
CREATE SCHEMA restricted;
CREATE SCHEMA ops;

-- Tenancy: one demo tenant in R0
CREATE TABLE core.tenant (
  tenant_id uuid PRIMARY KEY,
  name      text NOT NULL,
  region    text NOT NULL CHECK (region IN ('UAE','KSA')),
  ai_policy text NOT NULL CHECK (ai_policy IN ('enabled','disabled')),
  llm_route text
);
INSERT INTO core.tenant VALUES
  ('00000000-0000-0000-0000-000000000001', 'White Spaces demo', 'UAE', 'enabled', 'default');

-- Ingest batches: same files twice = same files_hash = no-op
CREATE TABLE ops.ingest_batch (
  batch_id         bigserial PRIMARY KEY,
  tenant_id        uuid NOT NULL REFERENCES core.tenant,
  as_of            date NOT NULL,
  files_hash       bytea NOT NULL,
  files            jsonb NOT NULL,
  status           text NOT NULL CHECK (status IN ('landed','rejected','published')),
  snapshot_version int,
  loaded_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, files_hash)
);

-- Landing table: every source row as it arrived, with its file line number
CREATE TABLE raw.csv_row (
  batch_id bigint NOT NULL REFERENCES ops.ingest_batch,
  file     text NOT NULL,
  row_no   int NOT NULL,
  data     jsonb NOT NULL,
  PRIMARY KEY (batch_id, file, row_no)
);

CREATE TABLE core.coach (
  tenant_id uuid NOT NULL REFERENCES core.tenant,
  coach_id text NOT NULL,
  display_name text NOT NULL,
  languages text[] NOT NULL,
  max_active_coachees int CHECK (max_active_coachees > 0),   -- null when flagged by R13
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, coach_id)
);

CREATE TABLE core.coachee (
  tenant_id uuid NOT NULL,
  coachee_id text NOT NULL,
  display_name text NOT NULL,
  bank text NOT NULL, sub_sector text, location text NOT NULL, function text NOT NULL,
  role_type text NOT NULL CHECK (role_type IN ('finance','non-finance')),
  nat_track text NOT NULL CHECK (nat_track IN ('Emiratisation','Saudisation','None')),
  coach_id text NOT NULL,
  sponsor_id text NOT NULL,                  -- synthetic: SP-<coachee_id>
  sponsor_role text,
  engagement_start date NOT NULL,
  engagement_end date CHECK (engagement_end IS NULL OR engagement_end >= engagement_start),
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, coachee_id),
  FOREIGN KEY (tenant_id, coach_id) REFERENCES core.coach
);
CREATE INDEX ON core.coachee (tenant_id, coach_id);
CREATE INDEX ON core.coachee (tenant_id, sponsor_id);

CREATE TABLE core.goal (
  tenant_id uuid NOT NULL,
  goal_id text NOT NULL,
  coachee_id text NOT NULL,
  statement text NOT NULL, competency text NOT NULL,
  baseline smallint CHECK (baseline BETWEEN -2 AND 2),   -- null only when flagged by R4b
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, goal_id),
  FOREIGN KEY (tenant_id, coachee_id) REFERENCES core.coachee
);

-- Levels are versioned: an approved AI draft closes the old rows and adds new ones
CREATE TABLE core.goal_level (
  tenant_id uuid NOT NULL,
  goal_id text NOT NULL,
  level smallint NOT NULL CHECK (level BETWEEN -2 AND 2),
  description text NOT NULL CHECK (length(trim(description)) > 0),
  source text NOT NULL CHECK (source IN ('csv','ai_draft_approved','coach_edit')),
  valid_from timestamptz NOT NULL DEFAULT now(),
  valid_to timestamptz,
  PRIMARY KEY (tenant_id, goal_id, level, valid_from),
  FOREIGN KEY (tenant_id, goal_id) REFERENCES core.goal
);
CREATE UNIQUE INDEX goal_level_current ON core.goal_level (tenant_id, goal_id, level) WHERE valid_to IS NULL;

CREATE TABLE core.session (
  tenant_id uuid NOT NULL,
  session_id text NOT NULL,
  goal_id text NOT NULL,
  session_date date NOT NULL,
  gas_rating smallint NOT NULL CHECK (gas_rating BETWEEN -2 AND 2),
  commitments_made smallint NOT NULL CHECK (commitments_made >= 0),
  commitments_kept smallint NOT NULL CHECK (commitments_kept BETWEEN 0 AND commitments_made),
  sponsor_checkin boolean NOT NULL,
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, session_id),
  UNIQUE (tenant_id, goal_id, session_date),
  FOREIGN KEY (tenant_id, goal_id) REFERENCES core.goal
);
CREATE INDEX ON core.session (tenant_id, goal_id, session_date DESC) INCLUDE (gas_rating);

-- Restricted data: private note (encrypted) and escalation flag, owning coach only
CREATE TABLE restricted.session_private (
  tenant_id uuid NOT NULL,
  session_id text NOT NULL,
  coach_id text NOT NULL,                    -- denormalised so the RLS check is one comparison
  private_note_enc bytea,                    -- pgp_sym_encrypt; key from the app env, never stored here
  escalation boolean NOT NULL,
  PRIMARY KEY (tenant_id, session_id),
  FOREIGN KEY (tenant_id, session_id) REFERENCES core.session
);

CREATE TABLE ops.data_issue (
  issue_id bigserial PRIMARY KEY,
  batch_id bigint NOT NULL REFERENCES ops.ingest_batch,
  file text NOT NULL, row_no int NOT NULL, row_key text, column_name text, bad_value text,
  rule_id text NOT NULL,
  action text NOT NULL CHECK (action IN ('block','flag','correct')),
  note text NOT NULL
);

CREATE TABLE ops.ai_draft (
  draft_id bigserial PRIMARY KEY,
  tenant_id uuid NOT NULL, goal_id text NOT NULL,
  levels jsonb NOT NULL,
  prompt_version text NOT NULL, model text NOT NULL,
  status text NOT NULL CHECK (status IN ('draft','approved','rejected')),
  created_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  decided_by text, decided_at timestamptz,
  CHECK ((status = 'draft') = (decided_by IS NULL))
);

CREATE TABLE ops.ai_invocation (
  id bigserial PRIMARY KEY, tenant_id uuid NOT NULL,
  use_case text NOT NULL, prompt_version text NOT NULL, model text NOT NULL, region text NOT NULL,
  input_tokens int, output_tokens int, latency_ms int,
  outcome text NOT NULL CHECK (outcome IN ('ok','schema_fail','timeout','error','blocked','unavailable')),
  at timestamptz NOT NULL DEFAULT now()
);

-- Append-only, hash-chained audit log
CREATE TABLE ops.audit_log (
  seq bigserial PRIMARY KEY,
  at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid NOT NULL, actor text NOT NULL, action text NOT NULL, target text NOT NULL,
  prev_hash bytea, row_hash bytea NOT NULL
);

-- Row-level security (PRD 9.4). Identity is set per transaction by the API:
--   set_config('app.tenant'|'app.role'|'app.subject', value, true)
-- current_setting(..., true) returns null when unset, so an unset identity sees nothing.
CREATE FUNCTION core.cur(name text) RETURNS text LANGUAGE sql STABLE
  AS $$ SELECT current_setting('app.' || name, true) $$;

ALTER TABLE core.tenant ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_scope ON core.tenant USING (tenant_id::text = core.cur('tenant'));

ALTER TABLE core.coach ENABLE ROW LEVEL SECURITY;
CREATE POLICY coach_scope ON core.coach USING (
  tenant_id::text = core.cur('tenant') AND core.cur('role') IN ('coach','partner'));

ALTER TABLE core.coachee ENABLE ROW LEVEL SECURITY;
CREATE POLICY coachee_scope ON core.coachee USING (
  tenant_id::text = core.cur('tenant') AND (
       core.cur('role') = 'partner'
    OR (core.cur('role') = 'coach'   AND coach_id   = core.cur('subject'))
    OR (core.cur('role') = 'sponsor' AND sponsor_id = core.cur('subject'))
    OR (core.cur('role') = 'coachee' AND coachee_id = core.cur('subject'))));

-- Goals, levels and sessions inherit the coachee scope: the subquery is itself filtered by RLS
ALTER TABLE core.goal ENABLE ROW LEVEL SECURITY;
CREATE POLICY goal_scope ON core.goal USING (EXISTS (
  SELECT 1 FROM core.coachee c WHERE c.tenant_id = goal.tenant_id AND c.coachee_id = goal.coachee_id));

ALTER TABLE core.session ENABLE ROW LEVEL SECURITY;
CREATE POLICY session_scope ON core.session USING (EXISTS (
  SELECT 1 FROM core.goal g WHERE g.tenant_id = session.tenant_id AND g.goal_id = session.goal_id));

ALTER TABLE core.goal_level ENABLE ROW LEVEL SECURITY;
CREATE POLICY level_read ON core.goal_level FOR SELECT USING (EXISTS (
  SELECT 1 FROM core.goal g WHERE g.tenant_id = goal_level.tenant_id AND g.goal_id = goal_level.goal_id));
-- Only the owning coach may write levels (AI draft approval)
CREATE POLICY level_insert ON core.goal_level FOR INSERT WITH CHECK (core.cur('role') = 'coach' AND EXISTS (
  SELECT 1 FROM core.goal g WHERE g.tenant_id = goal_level.tenant_id AND g.goal_id = goal_level.goal_id));
CREATE POLICY level_update ON core.goal_level FOR UPDATE USING (core.cur('role') = 'coach' AND EXISTS (
  SELECT 1 FROM core.goal g WHERE g.tenant_id = goal_level.tenant_id AND g.goal_id = goal_level.goal_id));

ALTER TABLE restricted.session_private ENABLE ROW LEVEL SECURITY;
CREATE POLICY private_owner ON restricted.session_private USING (
  tenant_id::text = core.cur('tenant')
  AND core.cur('role') = 'coach'
  AND coach_id = core.cur('subject'));

-- Grants. app_user: read through RLS, write only AI drafts, approvals and audit rows.
GRANT USAGE ON SCHEMA core, restricted, ops TO app_user;
GRANT EXECUTE ON FUNCTION core.cur(text) TO app_user, ingest_user;
GRANT SELECT ON ALL TABLES IN SCHEMA core TO app_user;
GRANT INSERT, UPDATE ON core.goal_level TO app_user;
GRANT SELECT ON restricted.session_private TO app_user;
GRANT SELECT ON ops.ingest_batch, ops.data_issue TO app_user;
GRANT SELECT, INSERT, UPDATE ON ops.ai_draft TO app_user;
GRANT INSERT ON ops.ai_invocation TO app_user;
GRANT SELECT, INSERT ON ops.audit_log TO app_user;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ops TO app_user;
REVOKE UPDATE, DELETE, TRUNCATE ON ops.audit_log FROM PUBLIC, app_user;

-- ingest_user: loads and publishes; never reads AI or audit tables
GRANT USAGE ON SCHEMA raw, core, restricted, ops TO ingest_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA raw, core, restricted TO ingest_user;
GRANT SELECT, INSERT, UPDATE ON ops.ingest_batch TO ingest_user;
GRANT SELECT, INSERT ON ops.data_issue TO ingest_user;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ops TO ingest_user;
