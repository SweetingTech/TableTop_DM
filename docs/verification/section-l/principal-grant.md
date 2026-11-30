# Campaign operator principal

| Grant | World capabilities |
| --- | --- |
| Ordinary management | `campaign.operator`, `world.read`, `world.read.all`, `action.propose`, `action.commit`, `entity.create`, `entity.control`, `entity.act`, `faction.manage`, `divine.invoke` |
| Optional timeline operations | `campaign.operator.revise`, `run.branch`, `mind.read.all`, `mind.write.all`, `entity.read.secret` |

The provisioning route requires the administrator's current `canonical.promote` capability in
the requested world. The campaign continuation service uses the optional timeline grant and the
existing revision authority. Browser sessions dispatch tools as their own actors. The operator
service binds its own actor and typed tool contracts without a browser account.

The [reference grant test](../../../tests/unit/kernel/test_campaign_operator_principal.py) checks
grant authorization, impostor rejection, enabling, explicit timeline access, and revocation.
The [durable grant test](../../../tests/integration/test_campaign_operator_principal.py) verifies
that the separate actor commits to its world after restart and that stale synchronization leaves
an administrator's revocation in effect. It checks the stored capability from both worlds.
