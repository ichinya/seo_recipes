-- Only for the disposable cluster in run.py. Roles and data are rolled back.
CREATE ROLE fixture_owner NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE anon NOLOGIN;
CREATE ROLE fixture_bypass NOLOGIN BYPASSRLS;
CREATE SCHEMA lab AUTHORIZATION fixture_owner;
SET LOCAL ROLE fixture_owner;
CREATE TABLE lab.memberships (
    actor text PRIMARY KEY, tenant text NOT NULL
);
INSERT INTO lab.memberships VALUES ('owner-a','a'), ('member-a','a'), ('stranger-b','b');
CREATE TABLE lab.pages (
    id int PRIMARY KEY, tenant text NOT NULL, title text NOT NULL, internal_note text NOT NULL DEFAULT 'internal'
);
INSERT INTO lab.pages (id, tenant, title) VALUES (1,'a','alpha'), (2,'b','beta');

-- The local runner sets the simulated identity. A custom GUC is not authentication.
CREATE FUNCTION lab.my_tenant() RETURNS text
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
    AS $$ SELECT tenant FROM lab.memberships WHERE actor = current_setting('fixture.actor', true) $$;
REVOKE ALL ON FUNCTION lab.my_tenant() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION lab.my_tenant() TO authenticated;
GRANT USAGE ON SCHEMA lab TO authenticated, anon, fixture_bypass;
GRANT SELECT ON lab.pages TO fixture_bypass;
ALTER TABLE lab.pages ENABLE ROW LEVEL SECURITY;
ALTER TABLE lab.pages FORCE ROW LEVEL SECURITY;
GRANT SELECT (id,tenant,title) ON lab.pages TO authenticated, anon;
GRANT INSERT (id,tenant,title), UPDATE (tenant,title), DELETE ON lab.pages TO authenticated;
CREATE POLICY visible ON lab.pages FOR SELECT TO authenticated USING (tenant = lab.my_tenant());
CREATE POLICY edit ON lab.pages FOR UPDATE TO authenticated
    USING (tenant = lab.my_tenant()) WITH CHECK (tenant = lab.my_tenant());
CREATE POLICY add_page ON lab.pages FOR INSERT TO authenticated WITH CHECK (tenant = lab.my_tenant());
CREATE POLICY remove ON lab.pages FOR DELETE TO authenticated USING (tenant = lab.my_tenant());
RESET ROLE;
