-- One row per onboarding job attempt that called the model (#222).
-- The monthly token and cost limits add these rows up. Safe to rerun.
-- Apply after 014. Fresh databases use SQLAlchemy create_all.
BEGIN;
CREATE TABLE IF NOT EXISTS onboarding_job_runs (
    id UUID PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES onboarding_jobs(id),
    attempt INTEGER NOT NULL,
    outcome VARCHAR(20) NOT NULL,
    finished_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    model_provider VARCHAR(50),
    model_name VARCHAR(200),
    prompt_version VARCHAR(100),
    model_calls INTEGER NOT NULL,
    prompt_tokens INTEGER,
    output_tokens INTEGER,
    model_duration_ms INTEGER,
    cost_usd NUMERIC(12, 6)
);
CREATE INDEX IF NOT EXISTS ix_onboarding_job_runs_job_id ON onboarding_job_runs (job_id);
CREATE INDEX IF NOT EXISTS ix_onboarding_job_runs_finished_at ON onboarding_job_runs (finished_at);

-- Keep what #161 already recorded: the latest attempt of each finished job.
-- Earlier attempts were overwritten and can't be recovered.
INSERT INTO onboarding_job_runs (
    id, job_id, attempt, outcome, finished_at, model_provider, model_name,
    prompt_version, model_calls, prompt_tokens, output_tokens, model_duration_ms
)
SELECT gen_random_uuid(), j.id, j.attempts,
       CASE j.status WHEN 'pending' THEN 'retrying' ELSE j.status END,
       COALESCE(j.finished_at, j.started_at, j.created_at), j.model_provider,
       j.model_name, j.prompt_version, j.model_calls, j.prompt_tokens,
       j.output_tokens, j.model_duration_ms
FROM onboarding_jobs j
WHERE j.model_calls > 0
  AND j.status <> 'running'
  AND NOT EXISTS (SELECT 1 FROM onboarding_job_runs r WHERE r.job_id = j.id);
COMMIT;
