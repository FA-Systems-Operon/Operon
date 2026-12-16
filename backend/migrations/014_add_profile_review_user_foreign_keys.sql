-- Apply after 013 once the users table exists. Run with psql -v ON_ERROR_STOP=1.
-- Fresh databases use create_all.
DO $$
DECLARE
    orphans text;
BEGIN
    LOCK TABLE client_profile_versions, users IN SHARE ROW EXCLUSIVE MODE;

    SELECT string_agg(
        format('client_profile_versions id=%s %s=%s', v.id, r.field, r.user_id),
        E'\n' ORDER BY v.id, r.field
    ) INTO orphans
    FROM client_profile_versions v
    CROSS JOIN LATERAL (VALUES ('approved_by', v.approved_by),
                               ('rejected_by', v.rejected_by)) r(field, user_id)
    WHERE r.user_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = r.user_id);

    IF orphans IS NOT NULL THEN
        RAISE EXCEPTION E'Unknown review users. Migration stopped:\n%', orphans;
    END IF;

    ALTER TABLE client_profile_versions
        ADD CONSTRAINT client_profile_versions_approved_by_fkey
            FOREIGN KEY (approved_by) REFERENCES users(id),
        ADD CONSTRAINT client_profile_versions_rejected_by_fkey
            FOREIGN KEY (rejected_by) REFERENCES users(id);
END $$;

-- Downgrade: run the following statement separately.
/*
ALTER TABLE client_profile_versions
    DROP CONSTRAINT client_profile_versions_approved_by_fkey,
    DROP CONSTRAINT client_profile_versions_rejected_by_fkey;
*/
