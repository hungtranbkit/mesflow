-- READ-ONLY gate for switching MESFLOW_KIOSK_TOKEN_ENFORCEMENT observe -> enforce.
-- Run AFTER the release is deployed in observe mode and has soaked
-- (needs migration 0062). Never selects credential material.
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f kiosk_token_enforce_gate.sql
BEGIN TRANSACTION READ ONLY;

\echo 'A. ACTIVE hardware kiosks and the token state their heartbeats present'
SELECT ki.display_number, left(ki.device_uuid,8) AS uuid8,
       max(o.last_seen_at) FILTER (WHERE o.route='/api/station/heartbeat' AND o.reason='ok')       AS last_hb_ok,
       max(o.last_seen_at) FILTER (WHERE o.route='/api/station/heartbeat' AND o.reason<>'ok')      AS last_hb_bad,
       ki.last_seen_at
  FROM kiosk_identities ki LEFT JOIN kiosk_token_observations o ON o.device_uuid=ki.device_uuid
 WHERE ki.status='ACTIVE' AND ki.device_uuid NOT ILIKE 'WEB-%'
 GROUP BY 1,2,ki.last_seen_at ORDER BY 1 NULLS LAST,2;

\echo 'B. would-be refusals on token-gated routes (GO for enforce requires 0 rows for ACTIVE kiosks within the soak window)'
SELECT left(o.device_uuid,8) AS uuid8, ki.status, o.route, o.reason, o.last_outcome, o.hits, o.first_seen_at, o.last_seen_at
  FROM kiosk_token_observations o LEFT JOIN kiosk_identities ki ON ki.device_uuid=o.device_uuid
 WHERE o.reason<>'ok' AND o.route<>'/api/station/heartbeat'
 ORDER BY o.last_seen_at DESC LIMIT 50;

\echo 'C. ACTIVE hardware kiosks silent during the soak (no heartbeat at all): cannot be judged -> NO-GO for them'
SELECT left(device_uuid,8) AS uuid8, display_number, last_seen_at FROM kiosk_identities
 WHERE status='ACTIVE' AND device_uuid NOT ILIKE 'WEB-%'
   AND (last_seen_at IS NULL OR last_seen_at < CURRENT_TIMESTAMP - INTERVAL '24 hours');

\echo 'D. revoked identities set ACTIVE again without re-enrollment (refused in every mode; re-enroll them)'
SELECT left(device_uuid,8) AS uuid8, display_number, credential_revoked_at FROM kiosk_identities
 WHERE status='ACTIVE' AND credential_revoked_at IS NOT NULL;

ROLLBACK;
