"""Independent QA harness for Main-first + Local Standby / Emergency (PR #81).

Test-only package. Nothing here is product code: `model.py` is a reference
ORACLE used to prove the scenarios are executable and can detect defects
(see the mutants in tests/test_standby_qa_harness.py). The real
implementation (Dell lane: migration 0064 + /api/standby/v1) is bound
through `adapters.py` / `contract.json` once its contract is pushed.
"""
