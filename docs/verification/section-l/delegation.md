# Bounded operator delegation

Run the durable delegation and task tests against PostgreSQL and Redis on the isolated integration
stack.

```powershell
$env:TTDM_INTEGRATION = '1'
uv run pytest -m integration -v tests/integration/test_operator_delegation.py tests/integration/test_operator_tasks.py
```

The restart test saves a delegated child and expires the parent worker's lease before it can
record progress. A fresh worker completes the child, then reads its final status and receipts
while resuming the parent. The test checks that the command ledger has one entry for the
child's spawn step and that a player cannot read the child task.

The scope test rejects nested delegation, archived-branch steps, timeline operations,
unrecognized arguments, and more than eight child steps. Cancelling the parent cancels its
unstarted child. The migration test applies 034 after 033, verifies rollback and repeated
application, retains the preexisting task, and rejects an incomplete child reference.
