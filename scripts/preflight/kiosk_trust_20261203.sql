-- READ-ONLY preflight for the 2026-12-03 kiosk trust release
-- (#69 kiosk own-token, #70 login hardening + 0060, B8 durable revoke + 0061).
-- Run as a read-only role or inside this transaction; it never writes and
-- never selects credential material (token_hash / enroll_secret_hash / password_hash).
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f kiosk_trust_20261203.sql
BEGIN TRANSACTION READ ONLY;

\echo '1. schema position (expect 0059 before this release; 0062 after)'
SELECT version_num FROM alembic_version;

\echo '2. kiosk identities by status / credential presence'
SELECT status, (device_uuid ILIKE 'WEB-%') AS web_kiosk,
       count(*) AS n, count(*) FILTER (WHERE token_hash<>'') AS with_token
  FROM kiosk_identities GROUP BY 1,2 ORDER BY 1,2;

\echo '3. rows migration 0061 will change (non-ACTIVE holding a token; stale approval windows)'
SELECT count(*) FILTER (WHERE status<>'ACTIVE' AND token_hash<>'') AS revoked_still_holding_token,
       count(*) FILTER (WHERE status<>'PENDING' AND (enroll_approved_until IS NOT NULL OR enroll_station_id IS NOT NULL)) AS stale_windows
  FROM kiosk_identities;

\echo '4. #69 impact: ACTIVE hardware kiosks with NO token cannot use offline-snapshot/events-sync/group routes'
\echo '   (non-zero -> set MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1 temporarily, or re-enroll them first)'
SELECT count(*) AS active_hardware_without_token,
       max(last_seen_at) AS most_recent_seen
  FROM kiosk_identities WHERE status='ACTIVE' AND device_uuid NOT ILIKE 'WEB-%' AND token_hash='';

\echo '5. ACTIVE hardware kiosks seen in the last 24 h (must all carry a token after #69)'
SELECT count(*) AS active_hardware_seen_24h,
       count(*) FILTER (WHERE token_hash='') AS of_which_tokenless
  FROM kiosk_identities WHERE status='ACTIVE' AND device_uuid NOT ILIKE 'WEB-%'
   AND last_seen_at > CURRENT_TIMESTAMP - INTERVAL '24 hours';

\echo '6. #70 / 0060 sizing: audit rows the concurrent partial index will cover; recent login failures'
SELECT count(*) FILTER (WHERE action='LOGIN_FAILED') AS login_failed_rows,
       count(*) FILTER (WHERE action='LOGIN_FAILED' AND created_at > CURRENT_TIMESTAMP - INTERVAL '15 minutes') AS failed_last_15min,
       pg_size_pretty(pg_total_relation_size('audit_logs')) AS audit_logs_size
  FROM audit_logs;
SELECT lower(actor_username) AS username, count(*) AS failures_last_15min
  FROM audit_logs WHERE action='LOGIN_FAILED' AND created_at > CURRENT_TIMESTAMP - INTERVAL '15 minutes'
 GROUP BY 1 HAVING count(*) >= 10 ORDER BY 2 DESC LIMIT 10;   -- would be throttled (unknown clients) right after deploy

\echo '7. index/constraint state'
SELECT indexname FROM pg_indexes WHERE indexname='ix_audit_logs_login_failed_actor';
SELECT count(*) AS invalid_indexes FROM pg_index WHERE NOT indisvalid;

\echo '8. QR length census for ESP firmware buffers (lengths only, never payloads)'
\echo '   raw = UTF-8 bytes; encoded = URL percent-encoded length (unreserved A-Za-z0-9-._~ = 1, every other byte = 3)'
\echo '   firmware lookupQr buffer is char encoded[256] -> any encoded_len >= 256 is a P1 for the firmware lane'
\echo '   offline cache/session copies are char[96] -> any raw_bytes >= 96 is silently truncated offline (firmware lane)'
\echo '   (a table with zero rows prints no line)'
WITH q AS (
  SELECT 'operations' AS source, qr FROM operations
  UNION ALL SELECT 'employees', qr FROM employees),
m AS (
  SELECT source, octet_length(qr) AS raw_bytes,
         octet_length(qr) + 2*(octet_length(qr) - length(regexp_replace(qr,'[^A-Za-z0-9._~-]','','g'))) AS encoded_len
    FROM q)
SELECT source, count(*) AS n, max(raw_bytes) AS max_raw_bytes, max(encoded_len) AS max_encoded_len,
       count(*) FILTER (WHERE encoded_len >= 256) AS encoded_ge_256,
       count(*) FILTER (WHERE raw_bytes >= 96) AS raw_ge_96
  FROM m GROUP BY source ORDER BY source;

ROLLBACK;
