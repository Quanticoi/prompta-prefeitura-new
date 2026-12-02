CREATE SCHEMA IF NOT EXISTS prompta;
SET LOCAL search_path TO prompta;
CREATE TABLE IF NOT EXISTS legacy_records (
 entity text, legacy_id text, target_id text, data jsonb NOT NULL,
 provenance text NOT NULL DEFAULT 'legado sem evidência editorial', PRIMARY KEY(entity,legacy_id)
);
CREATE TABLE IF NOT EXISTS journals (
 id text PRIMARY KEY, name text NOT NULL, source text NOT NULL, schedule jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (
 journal text REFERENCES journals, version integer, published boolean NOT NULL DEFAULT false,
 rules jsonb NOT NULL, manifest jsonb NOT NULL, hash text NOT NULL,
 PRIMARY KEY(journal,version)
);
CREATE TABLE IF NOT EXISTS roles (name text PRIMARY KEY, permissions text[] NOT NULL, revision integer NOT NULL DEFAULT 1);
ALTER TABLE policies ADD COLUMN IF NOT EXISTS config jsonb NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS global_guardrails(version integer PRIMARY KEY, controls jsonb NOT NULL);
INSERT INTO global_guardrails VALUES(1,'{}') ON CONFLICT DO NOTHING;
ALTER TABLE journals ADD COLUMN IF NOT EXISTS recipients text[] NOT NULL DEFAULT '{}';
ALTER TABLE journals ADD COLUMN IF NOT EXISTS recipient_version integer NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email text UNIQUE NOT NULL, name text NOT NULL,
 password text NOT NULL, role text NOT NULL REFERENCES roles, scopes text[] NOT NULL, otp text,
 active boolean NOT NULL DEFAULT true, revision integer NOT NULL DEFAULT 1, last_login timestamptz, otp_step bigint
);
CREATE TABLE IF NOT EXISTS sessions (
 token text PRIMARY KEY, account uuid REFERENCES users, csrf text NOT NULL, expires timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS first_access (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), token text NOT NULL UNIQUE,
 email text NOT NULL, otp text NOT NULL, expires timestamptz NOT NULL, attempts integer NOT NULL DEFAULT 0
);
ALTER TABLE first_access ADD COLUMN IF NOT EXISTS destination text;
CREATE TABLE IF NOT EXISTS batches (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid REFERENCES users, key text NOT NULL,
 fingerprint text NOT NULL, created timestamptz NOT NULL DEFAULT now(), UNIQUE(owner_id,key)
);
CREATE TABLE IF NOT EXISTS runs (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), batch uuid REFERENCES batches, journal text NOT NULL,
 edition date NOT NULL, actual date, mode text NOT NULL CHECK(mode='homologacao'),
 version integer NOT NULL, policy_hash text NOT NULL, parent uuid REFERENCES runs,
 status text NOT NULL DEFAULT 'SOLICITADO', created timestamptz NOT NULL DEFAULT now(),
 manifest jsonb, findings jsonb, candidates jsonb, failure text,
 FOREIGN KEY(journal,version) REFERENCES policies, UNIQUE(batch,journal)
);
CREATE TABLE IF NOT EXISTS reports (
 run uuid REFERENCES runs, version integer NOT NULL, artifact jsonb NOT NULL, hash text NOT NULL,
 decision text, reason text, reviewer uuid REFERENCES users, decided timestamptz,
 PRIMARY KEY(run,version)
);
DO $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='runs'::regclass AND conname='runs_mode_allowed') THEN
  ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_mode_check;
  ALTER TABLE runs ADD CONSTRAINT runs_mode_allowed CHECK(mode IN ('homologacao','producao'));
 END IF;
END $$;
CREATE TABLE IF NOT EXISTS outbox (
 id bigserial PRIMARY KEY, run uuid REFERENCES runs, version integer NOT NULL DEFAULT 1,
 topic text NOT NULL, status text NOT NULL DEFAULT 'PENDENTE', attempts integer NOT NULL DEFAULT 0,
 next_at timestamptz NOT NULL DEFAULT now(), receipt text, UNIQUE(run,version,topic)
);
CREATE TABLE IF NOT EXISTS events (
 id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), actor uuid REFERENCES users,
 journal text REFERENCES journals, run uuid REFERENCES runs, action text NOT NULL, detail jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS model_calls (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), run uuid REFERENCES runs, agent text NOT NULL,
 model text NOT NULL, started timestamptz NOT NULL DEFAULT clock_timestamp(), ended timestamptz,
 input_tokens integer, output_tokens integer, result text
);
CREATE INDEX IF NOT EXISTS runs_journal_date ON runs(journal,edition);
CREATE TABLE IF NOT EXISTS model_outputs(run uuid REFERENCES runs,key text,output jsonb NOT NULL,PRIMARY KEY(run,key));
CREATE OR REPLACE VIEW current_reports AS
 SELECT DISTINCT ON(r.journal,r.edition,r.mode) p.run,p.version
 FROM reports p JOIN runs r ON r.id=p.run WHERE p.decision='aprovar'
 ORDER BY r.journal,r.edition,r.mode,p.decided DESC,p.version DESC,p.run;
ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS guardrail_version integer;
ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS price_version text;
ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS estimated_usd numeric;
ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS provider_request text;
CREATE TABLE IF NOT EXISTS conversations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL REFERENCES users,
 expires timestamptz NOT NULL DEFAULT now()+interval '24 hours'
);
ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS conversation uuid;
CREATE TABLE IF NOT EXISTS messages (
 id bigserial PRIMARY KEY, conversation uuid REFERENCES conversations ON DELETE CASCADE,
 question text NOT NULL, answer text NOT NULL, citations jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox(next_at) WHERE status='PENDENTE';

CREATE TABLE IF NOT EXISTS topic_requests (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), journal text NOT NULL REFERENCES journals,
 actor uuid NOT NULL REFERENCES users, requested text NOT NULL, created timestamptz NOT NULL DEFAULT now(),
 source_run uuid, source_version integer, source_item integer,
 FOREIGN KEY(source_run,source_version) REFERENCES reports(run,version)
);
CREATE TABLE IF NOT EXISTS topic_revisions (
 topic uuid REFERENCES topic_requests, revision integer NOT NULL, state text NOT NULL
 CHECK(state IN ('PROPOSTO','ATIVO','LIBERADO','RECUSADO')), config jsonb NOT NULL,
 starts timestamptz NOT NULL, ends timestamptz, reason text NOT NULL,
 actor uuid NOT NULL REFERENCES users, changed timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(topic,revision), CHECK(ends IS NULL OR ends>starts)
);
CREATE INDEX IF NOT EXISTS topic_journal ON topic_requests(journal);
CREATE TABLE IF NOT EXISTS agent_steps (
 id bigserial PRIMARY KEY, run uuid NOT NULL REFERENCES runs, version integer NOT NULL,
 job bigint REFERENCES outbox, attempt integer NOT NULL, step text NOT NULL, actor text NOT NULL,
 code text NOT NULL, inputs jsonb NOT NULL, outputs jsonb NOT NULL, evidence jsonb NOT NULL,
 started timestamptz NOT NULL, ended timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(run,version,job,attempt,step)
);
CREATE INDEX IF NOT EXISTS agent_steps_run ON agent_steps(run,id);
ALTER TABLE agent_steps ALTER COLUMN ended DROP NOT NULL;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS trigger_type text;
ALTER TABLE agent_steps ADD COLUMN IF NOT EXISTS agent_version text NOT NULL DEFAULT '1';
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS source_run uuid REFERENCES runs;

