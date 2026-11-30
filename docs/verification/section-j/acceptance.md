# Campaign setup and story acceptance

The [setup unit cases](../../../tests/unit/tabletop/test_campaign_setup.py) reject invalid
world references before any state change. The [setup PostgreSQL case](../../../tests/integration/test_campaign_world_setup.py)
installs a definition, places an existing body, retries after restart, and verifies replay.

The [faction test](../../../tests/integration/test_campaign_factions.py) schedules scouting and
gathering through a controlled leader. The clock runs the remaining plan after restart and
transfers one unit of finite local stock for a treasury cost. The
[divine test](../../../tests/integration/test_campaign_deities.py) records a follower petition,
then verifies a single blessing, power cost and expiry after restart.

The [story unit journey](../../../tests/unit/tabletop/test_campaign_story.py) installs the
same authored scenario on two fresh reference branches. In both, an unattended raid removes
two units of salt. A character who offers terms reaches **Uneasy truce**, with six units
remaining at the Saltworks. A character who leaves by boat reaches **Harbor abandoned**, and
a dependent raid leaves four units. Both branches replay. The other cases show an expired
clue, a dead informant, a party departure, a conflicting fixed scene and invalid prerequisites.

The [story PostgreSQL journey](../../../tests/integration/test_campaign_story.py) restarts
before the first clock tick. With no player request, the tick commits both the required raid
and an NPC-led faction scouting plan. The player's body stays at the wharf and the ending
remains open until their explicit choice. Only the visible route choices are exposed in the
scene. A later tick applies the dependent raid and repeating that tick leaves stock unchanged.

The [local PostgreSQL result](local-postgresql.junit.xml) records 13 passed cases at
`6448a862f68dbdd15fe0356a383b8b0a28c0468b`. It includes the four campaign cases, the
world-clock worker lane, and planned corrections. The machine hostname was omitted.
The same source passed the Chromium scene-refresh and world-time journeys.
The fast gate passed 771 Python unit and contract tests, 72 frontend tests, lint and the
production build. Mypy checked 177 source files.

Run the four durable campaign cases against disposable PostgreSQL and Redis.

```powershell
$env:TTDM_INTEGRATION = '1'
uv run pytest -v tests/integration/test_campaign_world_setup.py tests/integration/test_campaign_factions.py tests/integration/test_campaign_deities.py tests/integration/test_campaign_story.py
```
