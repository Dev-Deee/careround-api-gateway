-- The database user of a service with an audit log: works on every table, but can only add audit entries. up.sh runs this at every start,
-- as the owner, after the migrations (a new table needs the rights too). Variables: role, password.
SELECT format('CREATE ROLE %I', :'role') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
BEGIN;
ALTER ROLE :"role" LOGIN PASSWORD :'password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'role') \gexec
GRANT USAGE ON SCHEMA public TO :"role";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"role";
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO :"role";
REVOKE UPDATE, DELETE ON audit_log_entries, audit_missed_entries FROM :"role";
GRANT UPDATE (added_at, added_seq) ON audit_missed_entries TO :"role";
REVOKE INSERT, UPDATE, DELETE ON flyway_schema_history FROM :"role";
COMMIT;
