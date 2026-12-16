-- Add model, prompt version, token and time columns to onboarding_jobs (#161).
-- Safe to rerun. Apply after 005. Fresh databases use SQLAlchemy create_all.
BEGIN;
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS model_provider VARCHAR(50);
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS model_name VARCHAR(200);
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS prompt_version VARCHAR(100);
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS model_calls INTEGER NOT NULL DEFAULT 0;
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS prompt_tokens INTEGER;
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS output_tokens INTEGER;
ALTER TABLE onboarding_jobs ADD COLUMN IF NOT EXISTS model_duration_ms INTEGER;
COMMIT;
