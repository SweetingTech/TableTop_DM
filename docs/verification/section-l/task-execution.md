# Durable campaign operator task verification

- The restart case commits a typed spawn, stops before saving progress, expires its lease,
  and starts a fresh API and runner. Recovery finds the original event and the command ledger
  contains exactly one matching command.
- The dependency case blocks a child on a failed clock step. After an operator corrects
  the clock epoch, retry completes the same task and the child verifies the new time.
- The cancellation case stops the next step and retains the current leased receipt.
- The upgrade case applies migration 033 to a schema at 032. It checks DDL rollback,
  grant preservation, private row access, and the running lease constraint.

Run the [reference contract tests](../../../tests/unit/kernel/test_operator_tasks.py)
and the [PostgreSQL task tests](../../../tests/integration/test_operator_tasks.py) using the
[integration fixtures](../../TESTING.md).
