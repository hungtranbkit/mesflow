-- Restore Local Standby data archived by `MESFLOW_STANDBY_DOWNGRADE=archive` (RUNBOOK RB-8 step 6).
-- Run AFTER the database is back on 0064 (`alembic upgrade head`) and BEFORE the flag is turned ON:
--   psql -v ON_ERROR_STOP=1 -v archive=standby_archive_YYYYmmddHHMMSS -f restore-standby-archive.sql
-- One transaction. It refuses (and changes nothing) if any freshly created standby table already
-- holds a row, or if the archive does not contain all eight tables. Row counts are verified after
-- the move. The audit table gets its append-only trigger back on the public function.
\set ON_ERROR_STOP 1
BEGIN;
SELECT set_config('standby.archive', :'archive', true);
LOCK TABLE standby_audit, standby_decisions, standby_handbacks, standby_import_events, standby_activations,
           standby_activators, standby_station_grants, standby_nodes IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  arch text := current_setting('standby.archive');
  t text;
  n bigint;
  tables text[] := ARRAY['standby_nodes','standby_station_grants','standby_activators','standby_activations',
                         'standby_import_events','standby_decisions','standby_handbacks','standby_audit'];
  before jsonb := '{}';
BEGIN
  IF arch !~ '^standby_archive_[0-9]{14}$' THEN
    RAISE EXCEPTION 'not an archive schema name: %', arch;
  END IF;
  FOREACH t IN ARRAY tables LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', t) INTO n;
    IF n > 0 THEN
      RAISE EXCEPTION 'public.% already has % rows: refusing to restore over live data', t, n;
    END IF;
    IF to_regclass(format('%I.%I', arch, t)) IS NULL THEN
      RAISE EXCEPTION 'archive %.% is missing', arch, t;
    END IF;
    EXECUTE format('SELECT count(*) FROM %I.%I', arch, t) INTO n;
    before := before || jsonb_build_object(t, n);
  END LOOP;
  EXECUTE 'DROP TABLE public.standby_audit, public.standby_handbacks, public.standby_decisions, '
       || 'public.standby_import_events, public.standby_activations, public.standby_activators, '
       || 'public.standby_station_grants, public.standby_nodes';
  FOREACH t IN ARRAY tables LOOP
    EXECUTE format('ALTER TABLE %I.%I SET SCHEMA public', arch, t);
  END LOOP;
  FOREACH t IN ARRAY tables LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', t) INTO n;
    IF n <> (before ->> t)::bigint THEN
      RAISE EXCEPTION 'restore verification failed for %: % <> %', t, n, before ->> t;
    END IF;
  END LOOP;
  EXECUTE 'DROP TRIGGER IF EXISTS trg_standby_audit_append_only ON public.standby_audit';
  EXECUTE 'CREATE TRIGGER trg_standby_audit_append_only BEFORE UPDATE OR DELETE ON public.standby_audit '
       || 'FOR EACH ROW EXECUTE FUNCTION public.standby_audit_append_only()';
  EXECUTE format('DROP FUNCTION IF EXISTS %I.standby_audit_append_only()', arch);
  EXECUTE format('DROP SCHEMA %I', arch);      -- RESTRICT: fails if anything unexpected is left in it
  RAISE NOTICE 'restored from %: %', arch, before;
END $$;
COMMIT;
