REVOKE SELECT ON documents, provision_versions, provision_replacements, court_rulings, chunks
    FROM lacakite_readonly;
REVOKE USAGE ON SCHEMA public FROM lacakite_readonly;

-- The role stays while another database still grants it something.
DO $$
BEGIN
    DROP ROLE lacakite_readonly;
EXCEPTION
    WHEN dependent_objects_still_exist THEN
        RAISE NOTICE 'lacakite_readonly is still used by another database';
END
$$;
