-- Fail on the wrong SQLSTATE, cardinality, IDs, total state or effective role.
CREATE FUNCTION lab.check_case(
    label text, as_role name, actor text, rls boolean, statement text,
    wanted_state text, wanted_ids int[], wanted_rows text,
    write_only boolean DEFAULT false, wanted_count bigint DEFAULT NULL
) RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE
    actual_state text := '00000';
    ids int[];
    affected bigint;
    snapshot text;
BEGIN
    PERFORM set_config('fixture.actor', actor, true);
    EXECUTE format('SET LOCAL ROLE %I', as_role);
    IF current_user <> as_role OR row_security_active('lab.pages') IS DISTINCT FROM rls THEN
        RAISE EXCEPTION 'role or RLS mismatch in %', label;
    END IF;
    BEGIN
        IF write_only THEN
            EXECUTE statement;
            GET DIAGNOSTICS affected = ROW_COUNT;
        ELSE
            wanted_count := cardinality(wanted_ids);
            EXECUTE 'WITH changed AS (' || statement || ')
                     SELECT count(*), coalesce(array_agg(id ORDER BY id), ARRAY[]::int[]) FROM changed'
                INTO affected, ids;
        END IF;
    EXCEPTION WHEN insufficient_privilege THEN
        actual_state := SQLSTATE;
    END;
    RESET ROLE;
    SELECT string_agg(concat_ws('/', id, tenant, title, internal_note), ',' ORDER BY id)
        INTO snapshot FROM lab.pages;
    IF actual_state <> wanted_state OR ids IS DISTINCT FROM wanted_ids OR
       affected IS DISTINCT FROM wanted_count OR snapshot IS DISTINCT FROM wanted_rows THEN
        RAISE EXCEPTION 'case % failed (state %, count %, IDs %, snapshot match %)',
            label, actual_state, affected, ids, snapshot IS NOT DISTINCT FROM wanted_rows;
    END IF;
    RAISE NOTICE 'ok %', label;
END $$;
REVOKE ALL ON FUNCTION lab.check_case(text,name,text,boolean,text,text,int[],text,boolean,bigint) FROM PUBLIC;

\set base '1/a/alpha/internal,2/b/beta/internal'
\set all_rows 'SELECT id FROM lab.pages'
\set read_b 'SELECT id FROM lab.pages WHERE id=2'
\set change_a 'UPDATE lab.pages SET title=''edited'' WHERE id=1 RETURNING id'
\set remove_a 'DELETE FROM lab.pages WHERE id=1 RETURNING id'
\set insert_a 'INSERT INTO lab.pages(id,tenant,title) VALUES (3,''a'',''new'') RETURNING id'
SAVEPOINT grants;
REVOKE SELECT (id,tenant,title), INSERT (id,tenant,title), UPDATE (tenant,title), DELETE ON lab.pages FROM authenticated;
SELECT lab.check_case('no SELECT grant','authenticated','member-a',true,:'all_rows','42501',NULL,:'base');
GRANT SELECT (id,tenant,title) ON lab.pages TO authenticated;
SELECT lab.check_case('no INSERT grant','authenticated','member-a',true,:'insert_a','42501',NULL,:'base');
SELECT lab.check_case('no UPDATE grant','authenticated','member-a',true,:'change_a','42501',NULL,:'base');
SELECT lab.check_case('no DELETE grant','authenticated','member-a',true,:'remove_a','42501',NULL,:'base');
ROLLBACK TO grants;

SAVEPOINT policies;
DROP POLICY visible ON lab.pages;
SELECT lab.check_case('update without select policy','authenticated','member-a',true,:'change_a','00000','{}',:'base');
DROP POLICY edit ON lab.pages;
DROP POLICY add_page ON lab.pages;
DROP POLICY remove ON lab.pages;
SELECT lab.check_case('default deny','authenticated','member-a',true,:'all_rows','00000','{}',:'base');
SELECT lab.check_case('default insert','authenticated','member-a',true,:'insert_a','42501',NULL,:'base');
ROLLBACK TO policies;

SAVEPOINT ownership;
ALTER TABLE lab.pages NO FORCE ROW LEVEL SECURITY;
SELECT lab.check_case('table owner','fixture_owner','',false,:'all_rows','00000','{1,2}',:'base');
ROLLBACK TO ownership;
SELECT lab.check_case('forced owner','fixture_owner','',true,:'all_rows','00000','{}',:'base');
SELECT lab.check_case('explicit bypass','fixture_bypass','',false,:'all_rows','00000','{1,2}',:'base');

SELECT lab.check_case('anon read','anon','',true,:'all_rows','00000','{}',:'base');
SELECT lab.check_case('anon insert','anon','',true,:'insert_a','42501',NULL,:'base');
SELECT lab.check_case('anon update','anon','',true,:'change_a','42501',NULL,:'base');
SELECT lab.check_case('anon delete','anon','',true,:'remove_a','42501',NULL,:'base');
SELECT lab.check_case('missing actor','authenticated','',true,:'all_rows','00000','{}',:'base');
SELECT lab.check_case('tenant owner','authenticated','owner-a',true,:'all_rows','00000','{1}',:'base');
SELECT lab.check_case('member','authenticated','member-a',true,:'all_rows','00000','{1}',:'base');
SELECT lab.check_case('stranger','authenticated','stranger-b',true,:'all_rows','00000','{2}',:'base');
SELECT lab.check_case('hidden column','authenticated','member-a',true,
    'SELECT id,internal_note FROM lab.pages','42501',NULL,:'base');
SELECT lab.check_case('other read','authenticated','member-a',true,:'read_b','00000','{}',:'base');
SELECT lab.check_case('other update','authenticated','stranger-b',true,:'change_a','00000','{}',:'base');
SELECT lab.check_case('other delete','authenticated','stranger-b',true,:'remove_a','00000','{}',:'base');
SELECT lab.check_case('other insert','authenticated','stranger-b',true,:'insert_a','42501',NULL,:'base');
SELECT lab.check_case('move tenant','authenticated','member-a',true,
    'UPDATE lab.pages SET tenant=''b'' WHERE id=1 RETURNING id','42501',NULL,:'base');

-- A SELECT policy could reject the new row even with a permissive WITH CHECK.
-- Do not read target columns here. UPDATE USING selects the member's one row.
SELECT lab.check_case('foreign insert without returning','authenticated','member-a',true,
    'INSERT INTO lab.pages(id,tenant,title) VALUES (3,''b'',''new'')','42501',NULL,:'base',
    write_only => true);
SELECT lab.check_case('tenant move without returning','authenticated','member-a',true,
    'UPDATE lab.pages SET tenant=''b''','42501',NULL,:'base', write_only => true);

SAVEPOINT write_controls;
SELECT lab.check_case('own update without returning','authenticated','member-a',true,
    'UPDATE lab.pages SET tenant=''a'', title=''edited''','00000',NULL,'1/a/edited/internal,2/b/beta/internal',
    write_only => true, wanted_count => 1);
SELECT lab.check_case('own insert without returning','authenticated','member-a',true,
    'INSERT INTO lab.pages(id,tenant,title) VALUES (3,''a'',''new'')','00000',NULL,
    '1/a/edited/internal,2/b/beta/internal,3/a/new/internal', write_only => true, wanted_count => 1);
ROLLBACK TO write_controls;

-- Reading id in WHERE or RETURNING would also apply SELECT and could hide a broad DELETE policy.
SAVEPOINT delete_control;
SELECT lab.check_case('delete without returning','authenticated','member-a',true,
    'DELETE FROM lab.pages','00000',NULL,'2/b/beta/internal', write_only => true, wanted_count => 1);
ROLLBACK TO delete_control;

SELECT lab.check_case('own insert','authenticated','member-a',true,:'insert_a','00000','{3}',
    '1/a/alpha/internal,2/b/beta/internal,3/a/new/internal');
SELECT lab.check_case('own update','authenticated','member-a',true,:'change_a','00000','{1}',
    '1/a/edited/internal,2/b/beta/internal,3/a/new/internal');
SELECT lab.check_case('own delete','authenticated','member-a',true,:'remove_a','00000','{1}',
    '2/b/beta/internal,3/a/new/internal');
