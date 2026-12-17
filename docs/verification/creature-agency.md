# Persistent creatures and bonds

Tested December 17, 2026, in disposable local worlds. No campaign save was opened.
The [setup guide](../API_AND_WORKFLOWS.md#creatures-and-handlers) describes the commands.

## Local model observations

I used the character runner with Ollama `gemma3:4b` over its loopback OpenAI-compatible
endpoint. Each reasoning creature received a real choice of accepting or refusing
the handler's request. The harness supplied setup, requests, clock ticks and the handler's
westward step. It supplied no creature response. Both runs verified through branch replay.

| Setup | Model decision | Next action by the ordinary policy |
| --- | --- | --- |
| Juniper, an ownerless `CREATURE` with her own hound card, social instinct, follow training and a brass bell | Accepted | Moved from (1, 1) to (0, 1) after the handler left. Kept the bell. |
| Existing NPC body configured with shelter instinct and follow training | Refused | Stayed put after the handler left. |

These observations show that both choices can reach the game. They do not estimate
how often a creature will obey. Model replies can vary.

## A day out of sight

In two fresh reference worlds, a creature at (85, 89) started with 12 HP, a bell,
eight food units and zero hunger and fatigue. Its owner was elsewhere. I advanced one
clock by 86,400 seconds in a single command and the other by 24 one-hour commands.
Both creatures ate six meals, retained the bell and two units of food, stayed at
the same position and ended with 12 HP, zero hunger and 3,600 fatigue. Neither
owner's scene showed the absent creature. Both replays verified.

## Repeatable checks

- [Controller and clock tests](../../tests/unit/kernel/test_creature_agency.py) exercise
  training, injury, independent exploration, blocked hearing, stale follow steps,
  revocation during model deliberation and offscreen meals. One untrained creature
  refused to stay, accepted food from the same handler, then accepted the same request.
  The tests also check that a manager's tool catalog excludes the creature's answer.
- [PostgreSQL tests](../../tests/integration/test_creature_agency.py) rebuild the application
  after following and after two caregivers feed the same creature, exchange ownership,
  abandon and adopt it. Checks compare the exact body set, inventories, individual meal
  counts, memories and independent permissions. Both branch replays verified.
- In a separate worker test one Python process accepted the request and exited.
  The handler moved. A new process loaded the pending behavior from PostgreSQL and
  took the next step. The branch replay verified.
- In a trial fork, the original run's clock blocked care. After binding the trial's
  clock, a new handler could feed the creature there. Rebuilding the application
  showed that only the trial had spent the ration, recorded a bond and granted
  permission. The bell remained on both bodies in their respective branches.
  The canonical and trial replays both verified.

## Scope

These checks cover the command API and character worker. There is no dedicated creature
editor. Riding physics, summon lifetimes and the next campaign chapter remain separate.
