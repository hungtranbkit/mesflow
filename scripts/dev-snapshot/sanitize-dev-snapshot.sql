-- MESFlow DEV snapshot sanitizer (mesflow#64).
--
-- Source: this is the sanitizer that produced DEV DB
-- mesflow_snapshot_dev_20261201 on 2026-12-01. It was run as an inline psql
-- heredoc in a throwaway tmpfs staging container and was never committed, so
-- its bug could not be reviewed. It is codified here with two corrections:
--
--   1. employees.qr is WF|EMP|<sanitized employee_no>. The original wrote
--      'DEV-WORKER-'||id: no WF|EMP| prefix, so every printed badge and every
--      cached worker in the ESP offline catalogue was rejected as UNKNOWN_QR.
--   2. The surviving DEV admin keeps username 'admin' (the login page
--      default) instead of 'dev-admin'. No password hash is copied or passed
--      in: every account gets an unusable hash, and the operator sets the DEV
--      admin password afterwards with `python -m mesflow.cli reset-password admin`.
--
-- Run ONLY against a disposable staging copy, never against a live database:
--   psql -X -v ON_ERROR_STOP=1 --single-transaction -f sanitize-dev-snapshot.sql
-- (sanitize-and-verify.sh does this and then runs the read-only guard.)
-- employee_no is DEV- plus the id zero-padded to at least 5 digits; never
-- truncated (plain lpad(id,5) would cut id 123456 to 12345 and collide).
-- The file has no BEGIN/COMMIT of its own so the caller owns the transaction;
-- the assertion block at the end aborts it if any badge is not canonical.

UPDATE employees SET employee_no='DEV-'||lpad(id::text,greatest(5,length(id::text)),'0'), name='DEV QA Worker '||id, department='DEV QA', position='QA Operator', birth_date=NULL, hometown='', phone='', identity_number='', identity_issue_date=NULL, current_address='', start_date=NULL, end_date=NULL, contract_1='', contract_2='', team='DEV QA';
-- Badge derives from the sanitized number, never from a separate literal.
UPDATE employees SET qr='WF|EMP|'||employee_no;
-- Two steps so the unique username index never sees two 'admin' rows.
UPDATE users SET username='dev-disabled-'||id, display_name='DEV Disabled User '||id, password_hash='disabled-dev-account', active=false, must_change_password=false, session_epoch=coalesce(session_epoch,0)+1;
UPDATE users SET username='admin', display_name='DEV QA Administrator', role='admin', active=true WHERE id=(SELECT min(id) FROM users);
UPDATE stations SET code='DEV-'||id, name='DEV QA Station '||id, workshop='DEV', production_line='DEV QA';
UPDATE equipment SET code='DEV-'||id, name='DEV QA Equipment '||id, notes='';
UPDATE sales_orders SET customer_name='DEV QA Customer', contract_no='DEV-CONTRACT-'||id, notes='';
UPDATE production_orders SET notes='';
UPDATE parts SET drawing_path='';
UPDATE operations SET setup_note='', source_title=NULL, setup_source_raw=NULL;
UPDATE work_sessions SET note='', device_uuid='DEV-SNAPSHOT';
UPDATE operation_adjustments SET reason='Sanitized DEV snapshot', adjusted_by=NULL;
UPDATE qc_inspections SET inspector_user_id=NULL, defect_reason='';
UPDATE quantity_movements SET actor_id=NULL, actor_name='DEV QA', reason='Sanitized DEV snapshot', metadata_json='{}'::jsonb, correlation_id='DEV-SNAPSHOT-'||id, session_trace_id='DEV-SNAPSHOT-'||id;
UPDATE production_trace_events SET actor_id=NULL, actor_name='DEV QA', title='DEV snapshot event', description='Sanitized DEV snapshot', metadata_json='{}'::jsonb, correlation_id='DEV-SNAPSHOT-'||id, session_trace_id='DEV-SNAPSHOT-'||id;
UPDATE template_import_events SET original_filename='DEV sanitized workbook', error_message='';
UPDATE template_source_workbooks SET original_filename='DEV sanitized workbook';
UPDATE template_import_blobs SET storage_path='DEV_DISABLED';
UPDATE templates SET source_workbook='DEV_DISABLED', source_document_meta='{}';
UPDATE kiosk_ota_settings SET global_enabled=false, updated_by=NULL, reason='Disabled for sanitized DEV snapshot';
UPDATE scheduled_job_health SET last_started_at=NULL, last_finished_at=NULL, last_status='NOT_RUN_IN_DEV', last_error='', consecutive_failures=0, next_expected_at=NULL, last_success_at=NULL;
UPDATE system_meta SET value=gen_random_uuid()::text WHERE key IN ('mesflow_instance_binding','mesflow_instance_id');
UPDATE server_generation SET cluster_id=gen_random_uuid()::text, bumped_by='DEV snapshot', reason='DEV snapshot isolation';
DELETE FROM error_traces;
DELETE FROM action_logs;
DELETE FROM exception_history;
DELETE FROM session_exception_reviews;
DELETE FROM exception_records;
DELETE FROM audit_logs;
DELETE FROM system_audit_log;
DELETE FROM notification_deliveries;
DELETE FROM notifications;
DELETE FROM component_health_history;
DELETE FROM component_health_state;
DELETE FROM health_alerts;
DELETE FROM health_diagnostics_snapshots;
DELETE FROM health_metric_samples;
DELETE FROM log_retention_runs;
DELETE FROM ai_incident_analyses;
DELETE FROM predictive_insights;
DELETE FROM deployment_history;
DELETE FROM kpi_snapshots;
DELETE FROM penalty_tickets;
DELETE FROM kiosk_events;
DELETE FROM kiosk_client_events;
DELETE FROM kiosk_v2_events;
DELETE FROM kiosk_v2_projection;
DELETE FROM kiosk_idempotency;
DELETE FROM kiosk_status;
DELETE FROM kiosk_ota_deployment_targets;
DELETE FROM kiosk_ota_exclusions;
DELETE FROM kiosk_ota_events;
DELETE FROM kiosk_ota_stages;
DELETE FROM kiosk_ota_deployments;
DELETE FROM kiosk_identities;
DELETE FROM kiosk_firmware;

-- Fail closed: abort the whole transaction before anything is dumped,
-- encrypted, published or activated.
DO $$
DECLARE bad integer; total integer; admins integer;
BEGIN
  SELECT count(*) INTO total FROM employees;
  SELECT count(*) INTO bad FROM employees
   WHERE employee_no !~ '^DEV-[0-9]{5,}$' OR qr IS DISTINCT FROM 'WF|EMP|'||employee_no;
  IF bad > 0 THEN
    RAISE EXCEPTION 'DEV snapshot sanitizer: % of % employees have a non-canonical badge QR (expected WF|EMP|<employee_no>)', bad, total;
  END IF;
  SELECT count(*) INTO admins FROM users WHERE active;
  IF admins <> 1 OR NOT EXISTS (SELECT 1 FROM users WHERE active AND username='admin' AND role='admin') THEN
    RAISE EXCEPTION 'DEV snapshot sanitizer: expected exactly one active admin account, found %', admins;
  END IF;
END $$;
