# Campaign operator tool inventory

World managers can call every listed tool through the authenticated
[campaign operator endpoint](../../API_AND_WORKFLOWS.md#campaign-operator-tools).
The inventory response includes each request schema and the run and body requirements.

| Work | Typed tools | Authoritative result |
| --- | --- | --- |
| Inspect the world and install a campaign | `world.inspect`, `tabletop.campaign.setup` | World, branch, clock, visible operator facts, and the committed setup receipt |
| Spawn and place bodies | `tabletop.entity.spawn`, `tabletop.spatial.move`, `tabletop.map.configure` | New body and placement facts. Movement uses the authenticated controller and normal physical rules. |
| Configure and direct factions and gods | `tabletop.faction.configure`, `tabletop.faction.adjust_reputation`, `tabletop.faction.schedule`, `tabletop.divine.configure`, `tabletop.divine.bless` | Faction and deity rules, plan receipt, and the ordinary blessing event |
| Coordinate a party | `tabletop.party.create`, `invite`, `respond`, `leave`, `plan`, `follow`, `transfer_leadership`, `supplies` | Existing party actions. Each actor retains their normal invitation, consent and body-control checks. |
| Direct set pieces | `tabletop.campaign.configure_story` | Versioned campaign scenes, local prerequisites and fixed scenes on the simulated clock |
| Start, pause and advance time | `tabletop.clock.configure`, `tabletop.clock.advance` | Clock epoch, progress and committed outcomes |
| Capture and find a checkpoint | `checkpoint.begin`, `checkpoint.status`, `checkpoint.capture`, `checkpoint.release`, `checkpoint.list`, `checkpoint.inspect` | Held boundary state, archive receipt, and verified retained checkpoint |
| Restore and correct a timeline | `revision.prepare`, `revision.inspect`, `revision.cancel`, `revision.activate`, `revision.resume`, `tabletop.timeline.correct`, `tabletop.recovery.resurrect` | Exact revision plan, committed continuation, authorized correction or resurrection |
| Protect a living character | `tabletop.protection.configure`, `tabletop.protection.cancel` | Revision-checked rule and active protection |
| Inspect causes and verify results | `event.inspect`, `world.inspect`, `checkpoint.inspect`, `revision.inspect` | Branch-scoped causal event, current facts and typed checkpoint or revision receipt |

Run the [reference API tests](../../../tests/unit/kernel/test_campaign_operator_tools.py) and the
[durable checkpoint and revision journey](../../../tests/integration/test_campaign_operator_tools.py).
The durable journey uses the [PostgreSQL and Redis fixtures](../../TESTING.md).
