#!/usr/bin/env sh
set -eu

: "${MESFLOW_ENV:=test}"
: "${MESFLOW_SECRET_KEY:=mesflow-test-secret-key}"
export MESFLOW_ENV MESFLOW_SECRET_KEY

if [ "$MESFLOW_ENV" = "production" ]; then
  printf '%s\n' '[MESFlow TEST] Refusing to run tests with MESFLOW_ENV=production' >&2
  exit 2
fi
if [ -z "$MESFLOW_SECRET_KEY" ] || [ "$MESFLOW_SECRET_KEY" = "CHANGE_ME" ] || [ "$MESFLOW_SECRET_KEY" = "dev-only" ]; then
  printf '%s\n' '[MESFlow TEST] MESFLOW_SECRET_KEY is missing or unsafe' >&2
  exit 2
fi

printf '[MESFlow TEST] Environment: %s\n' "$MESFLOW_ENV"
mkdir -p test-results
printf '\n[MESFlow TEST] Local Standby node suite (standby/tests, required, no skips)\n'
./scripts/test/standby-node-tests.sh
# QA-ONLY TARGETED RUN (branch qa/standby-targeted-*, never merged): standby QA regressions only.
printf '\n[MESFlow TEST] QA targeted standby regressions\n'
pytest -q -rfEs --timeout=300 --junitxml=test-results/qa-targeted.xml \
  tests/test_standby_qa_gates_unit.py tests/test_standby_qa_bound_dell_local.py tests/test_standby_qa_harness.py \
  tests/integration/test_standby_downgrade_guard_qa_pg.py tests/integration/test_standby_regress_qa_pg.py \
  tests/integration/test_standby_migration_order_qa_pg.py tests/integration/test_standby_e2e_qa_pg.py \
  tests/integration/test_standby_migration_guard_pg.py
