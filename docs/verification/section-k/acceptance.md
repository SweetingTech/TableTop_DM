# Temporary character protection acceptance

| Criterion | Executable verification |
| --- | --- |
| K1 | [Rule tests](../../../tests/unit/tabletop/test_campaign_protection.py) exercise operator origin, positive expiry, valid milestone, revision fencing, exact retry, cancellation, and damage scope. The PostgreSQL journey also rejects a player's attempt to install a rule. |
| K2 | [Melee and policy tests](../../../tests/unit/tabletop/test_campaign_protection.py) assert damage and health are calculated before the first state write. The [durable pause case](../../../tests/integration/test_campaign_protection.py) injects an error after staging the clock and audit updates, verifies rollback, retries under a regular player account, and checks that an already leased tick cannot move the paused clock. |
| K3 | [Durable scene checks](../../../tests/integration/test_campaign_protection.py) find an ordinary damaging spell observation during the protected span and no observation for either rule setup or a denied action. Public receipts hide the intervention and its clock delta, and the command ledger redacts the reason parameter. |
| K4 | [Durable ferryman journey](../../../tests/integration/test_campaign_protection.py) accepts a quest, captures a checkpoint, reduces a 3-point spell at 2 HP to 1 point, restarts, and advances to exact expiry. The ferryman dies on the old branch. The operator activates the checkpoint, adds protection to the successor, and resumes. The same spell leaves the ferryman alive there, and the successor's player scene has none of the old branch's death events. |

Run the policy tests from the repository root.

```powershell
uv run pytest -q tests/unit/tabletop/test_campaign_protection.py
```

With the [PostgreSQL and Redis integration fixtures](../../TESTING.md) configured, run the
durable journeys.

```powershell
$env:TTDM_INTEGRATION = '1'
uv run pytest -q tests/integration/test_campaign_protection.py -m integration
```
