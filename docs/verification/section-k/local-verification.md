# Section K local verification

Tested PR head `c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87`.

The Windows fast gate passed with 774 Python unit and contract tests and 72 frontend tests.
Ruff lint and format, frontend lint, Vite build, and mypy on 178 source files also passed.
Chromium passed three journeys covering the tactical console, death recovery, and scene refresh.
No GitHub Actions rerun was used.

The complete integration lane passed on Linux with Python 3.11.18, PostgreSQL 16 and Redis 7.
Five processes ran `pytest -m integration -v` on disjoint file sets from a Git archive of the
exact head. The JUnit totals were 38, 44, 67, 45 and 53 passing cases, for 247 distinct cases
with zero failures, errors or skips. Each process used a separate PostgreSQL instance.

The [five-case JUnit report](protection-local-junit.xml) records local Python and PostgreSQL
verification from the same application and test tree. It records no failures, errors or skips.
The durable cases used local disposable PostgreSQL 16 and Redis 7. The browser journeys used
an isolated local reference server.

## K1 Operator authorization and lifetime

A regular authenticated player gets 403 when attempting to write a rule. Configuration requires
the subject, harm scope, conflict behavior, private reason, a future clock deadline, and exact
rule revision. Tests reject policy advice, empty reasons, expired deadlines, unknown milestones,
and stale writes. Tests show that a melee-only rule leaves spells unrestricted, and expires
at the exact clock boundary or immediately upon a completed scene. A cancellation advances
the rule version and removes the active rule.

[Rule input and handlers](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L25-L109)
· [Typed registrations](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L168-L187)
· [Rule tests](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/unit/tabletop/test_campaign_protection.py#L31-L93)

## K2 Physical application before any state commits

The guard runs after ordinary mechanical hit validation and before the combat and magic
handlers construct health, mana or action timing changes. It returns ordinary applied damage
for nonlethal outcomes. An ordinary player triggers the pause case with a valid attack. The
test injects a late transaction failure and verifies the branch rolls back to the exact
pre-action state hash. The retry commits only the pause and private intervention, and repeating
that action returns the original receipt. After restart, a worker's already leased tick cannot
commit, and the clock resumes through the authorized clock command.

[Guard](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L122-L166)
· [Melee](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/combat/__init__.py#L78-L127)
· [Spells](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/magic/tactical.py#L87-L132)
· [Durable pause test](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L142-L236)

## K3 Character privacy

The committed spell event records 1 damage. The player's scene includes an observation of that
spell and omits the rule setup event and the stopped attack. The
public stopped-action receipt contains no protection or clock delta. The database redacts the
reason in command parameters and retains it in the privileged rule projection after restart.

[Public receipt redaction](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/receipts.py#L15-L52)
· [Sensory emission boundary](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/kernel/event_factory.py#L44-L63)
· [Scene and ledger assertions](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L73-L99)

## K4 Death, expiry and rewind

A player accepts the ferryman's quest and the operator captures a checkpoint. An ordinarily
lethal 3-point spell from a visible raider leaves the ferryman at 1 HP with no death saves.
The rule survives restart. At its exact expiry the ferryman falls and subsequent damage
exhausts his death saves. Replay verifies the dead branch. The operator rewinds, installs
protection on the paused successor, and resumes. The same spell leaves the ferryman at 1 HP,
and replay independently verifies the successor. The player's scene on the successor omits
the old death, while the archived branch still records it.

[Durable ferryman and rewind test](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L40-L139)
