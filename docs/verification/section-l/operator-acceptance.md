# AI DM acceptance

```powershell
$env:TTDM_INTEGRATION = '1'
uv run python -m pytest -m integration -v tests/integration/test_operator_acceptance.py tests/integration/test_operator_planning.py
```

The runner blocks a plan that only inspects the world in response to “Create three rival
factions.” A valid plan creates exactly three new factions and checks every rivalry on the
active timeline. A separate task checks for the same rivalry before and after creation. It
retries the failed condition and retains its earlier inspection receipt. An additional case
verifies that a model's successful check for the wrong character cannot replace the manager's
requested check.

The worker resolves the offscreen Courier and the authored Capital Gate landmark by name. The
Courier takes three existing routine travel steps. A configured 30-second tick stops at the
actual sixth second and leaves the player's position intact. A fresh app and worker recover the
pending arrival check and state hash without another provider call.

A raid commits, the Ferryman dies, and the operator requests a return to the checkpoint before
the raid. The first `main.py operator-runner` process receives a plan over a loopback model
endpoint, activates the restored branch, protects the Ferryman, and resumes the clock. The test
stops that process with the final outcome pending and starts a second worker with the model off.
A repeated attack leaves the Ferryman at 1 HP. The raid reaches its completed stage on the new
branch. The worker resolves the checkpoint, the raid, and the Ferryman from the instruction.
The second process verifies checkpoint provenance, the Ferryman's survival and active protection,
the running clock, and the completed raid against the active timeline. It retains all four
earlier receipts. The original branch retains the death, while the player scene on the successor
omits the operator instruction and discarded attack events.

The provider returns deterministic fixture plans. The runner and clock use their normal
PostgreSQL paths and world-scoped grants. The migration case reconstructs an existing optional
grant, proves that the new permissions roll back, and reapplies the migration without widening
the ordinary operator grant.
