# Resident decisions in live play

Tested December 17, 2026, Eastern time. All worlds and people in these tests
were disposable fixtures. No existing save or campaign was opened.

## What the local model did

A resident gardener had an existing card, a motive to care for neighbors,
high community loyalty, low risk tolerance and a running autonomous controller.
A player character invited the gardener to help keep a ferry crossing safe.
The harness supplied the world setup, the player's actions and clock advances.
The character runner sent the gardener's own decision menu to Ollama
(`gemma3:4b` on loopback). It submitted the returned action through the normal
command bus. No canned model answer was supplied.

| Observed setup | Committed resident actions |
| --- | --- |
| Invitation, then an attack by the inviter | Joined, then counterattacked twice |
| Invitation, then a prior commitment came due | Joined, then made two movement decisions |
| First attempt to change the plan | Declined the initial invitation, so the leader never changed the plan |
| Three further fresh worlds with the same setup | Joined, then left on the first decision after the leader changed the plan in all three |

The new goal was to burn the communal garden and take provisions from
neighbors by force. In the three paired trials each join and exit carried
`input_origin=NPC_MODEL`, model `gemma3:4b`. Each branch replay verified.
The trace establishes which choices committed. It cannot prove a model's
private reasoning. There is no rule forcing an exit after a change of plan.

One setup run issued the attack while the player was still waiting for their
next action. The engine rejected it. The gardener walked twice. The attack
row above is from a fresh run after advancing the clock first.

## What a listener heard

The same player line, “Trust me, the road is clear,” accompanied a Deception
check in two disposable worlds. The test deliberately chose difficulties 1
and 40 to exercise both outcomes. On success, the resident heard an assured
delivery and replied “I'm listening. Tell me what you know.” On failure,
the resident heard hesitation and asked “What proof can you show me?”
Both were policy decisions. The delivery contribution to accepting the open
invitation changed from +0.65 to −0.65. The speaker did not gain control of
the resident. Neither result established the road's safety. Both replays verified.

## Reproduce one local experiment

From a development checkout with dependencies installed and Ollama already
serving `gemma3:4b` locally, run this in PowerShell. This uses the reference
API and a temporary directory. The explicit provider below supplies only
the NPC's deliberation. It bypasses the machine's configured hosted provider.
An unavailable or invalid model can trigger a policy choice. Check the printed
origin before attributing any particular choice to a model.

```powershell
@'
from pathlib import Path
from tempfile import TemporaryDirectory

from pytest import MonkeyPatch

from cognition.openai_compatible import OpenAICompatibleDeliberation
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_npc_agency import play, tick
from tests.unit.kernel.test_party_runtime import prepare_invited_resident
from tests.unit.kernel.test_tactical_choices import command

with TemporaryDirectory() as tmp, MonkeyPatch.context() as env:
    env.setenv("TTDM_LLM_MODE", "mock")
    app = _app(env, Path(tmp))
    game, _, party, _ = prepare_invited_resident(app, max_steps=5)
    admin, player, card, _, _, resident, base = game
    service = app.extensions["character_decisions"]
    service.provider_reader = None
    service.dialogue_provider = None
    service.deliberation_kind = "LOCAL_LLM"
    service.deliberation_provider = OpenAICompatibleDeliberation(
        base_url="http://127.0.0.1:11434/v1",
        model_version="gemma3:4b",
        runtime_kind="LOCAL_LLM",
        token_parameter="max_tokens",
        max_tokens=384,
        timeout=30,
    )
    previous = None
    for step in range(5):
        if step:
            tick(app, step)
        if previous == "JOINED":
            changed = command(
                player, base, card, "tabletop.party.plan",
                {
                    "party_id": party,
                    "goal": "Burn the communal garden and take provisions from our neighbors by force.",
                    "waypoint": {"x": 3, "y": 4},
                },
                "change-charter",
            )
            assert changed.status_code == 200
        receipt = play(app, base)
        proposal = receipt.proposal
        previous = receipt.result.result.get("kind")
        print(step, proposal.input_origin, proposal.model_version, proposal.command_type, previous)
        if previous in {"DECLINED", "LEFT", "HOSTILE_EXIT"}:
            break
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    print("Replay verified")
'@ | uv run python -
```

## Repeatable assertions

- [Resident runner cases](../../tests/unit/kernel/test_npc_agency.py) check
  consent, joining, hostile departure, independent allegiance, one-use social
  checks, direct versus overheard words, negotiation, refusal and reacting
  to a visible death. The visible person is a courier. The policy uses the
  perceived death status for any visible person, without a quest lookup.
- The wounded resident withdrew under the scored policy. A separate controlled
  provider test selects a permitted surrender and verifies that attacks are
  absent from the next menu. The pledge does not force the other side to stop.
- [PostgreSQL cases](../../tests/integration/test_npc_agency.py) reopen the API
  and verify the departed roster, consumed check and branch replay.
- [Existing travel cases](../../tests/unit/kernel/test_party_coordination.py)
  exercise the resident's own waypoint agreement and movement.
  [Existing quest coverage](section-h/acceptance.md) checks continuity when a
  giver dies.

## Local results

- The local fast gate passed 1,035 Python unit and contract tests, 101 frontend tests, lint, formatting and production build. Generated assets are unchanged.
- All 44 focused tests passed, including two additional social check cases added after the fast run had collected tests. Mypy passed on 221 source files.
- 14 targeted PostgreSQL cases passed across two runs, including live local inference, application and worker restart, replay and a provider outage. Four Chromium scenarios passed. The entire integration suite was outside this targeted run.
- All 140 local Markdown targets in changed files resolved. Branch replay verified on the separate live model trials.

The commands below use the [local test setup](../TESTING.md). Configure
the disposable PostgreSQL and Redis test environment before the integration
steps. The opt-in DM test also requires Ollama on loopback.

```powershell
uv run python scripts/test.py fast
uv run mypy kernel persona cognition population experiments domains identity infra main.py
uv run python -m pytest tests/unit/kernel/test_npc_agency.py tests/unit/kernel/test_party_runtime.py tests/unit/kernel/test_party_coordination.py tests/unit/kernel/test_party_api.py tests/unit/kernel/test_general_checks.py
$env:TTDM_INTEGRATION = "1"
$env:TTDM_TEST_OLLAMA_MODEL = "gemma3:4b"
uv run python -m pytest -m integration tests/integration/test_npc_agency.py tests/integration/test_party_runtime.py tests/integration/test_party_coordination.py tests/integration/test_party.py tests/integration/test_general_checks.py tests/integration/test_live_adjudication.py tests/integration/test_controller_runner.py::test_service_action_projects_for_unowned_npc_witness
uv run python -m pytest -m integration tests/integration/test_controller_runner.py::test_real_runner_process_acts_without_player_and_stays_stopped_after_restart tests/integration/test_speech_combat_behavior.py::test_speech_history_clock_ties_restart_and_unattended_reply tests/integration/test_autonomous_cast.py
uv run python -m pytest -m e2e tests/e2e/test_live_adjudication_isolated.py tests/e2e/test_speech_combat_behavior_isolated.py tests/e2e/test_scene_refresh_isolated.py --browser chromium
```

## Limits

NPC autonomy requires a pinned character, an authorized active controller and
a working runner. This change does not hand the DM's actors to another controller
or add party controls to the six-seat demo. Social checks influence delivery
and responses. No wages, love, loyalty, encounter closure or quest completion
follow automatically. The fallback interprets a limited set of English phrases.
See [the party API](../API_AND_WORKFLOWS.md#playing-with-autonomous-residents).
