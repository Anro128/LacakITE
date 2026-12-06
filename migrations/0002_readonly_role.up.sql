-- Roles belong to the whole cluster, so another database may have created this one already.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lacakite_readonly') THEN
        CREATE ROLE lacakite_readonly NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO lacakite_readonly;
GRANT SELECT ON documents, provision_versions, provision_replacements, court_rulings, chunks
    TO lacakite_readonly;
