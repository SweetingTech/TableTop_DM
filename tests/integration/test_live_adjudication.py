"""The production operator loop resolves a saved intention after a worker restart."""

import os
from uuid import UUID

import pytest

from cognition.openai_compatible import OpenAICompatibleOperator
from domains.tabletop.checks import ATTEMPT, latest
from kernel.reference_library import UploadMetadata
from tests.integration.test_action_rules import player_after_restart
from tests.integration.test_operator_tasks import world_grant
from tests.integration.test_reference_library import sample_pdf
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_speech_combat_behavior import prepare
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "live",
    [
        False,
        pytest.param(
            True,
            marks=pytest.mark.skipif(
                not os.getenv("TTDM_TEST_OLLAMA_MODEL"), reason="opt in to local model inference"
            ),
        ),
    ],
)
def test_saved_check_private_books_and_replay(
    isolated_integration_stack, monkeypatch, tmp_path, live
):
    app, (admin, player, card, path, run, _, base) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    world = UUID(base["world_id"])
    world_grant(admin, base)
    library = app.extensions["operator_task_runner"].references
    for section, text in (
        (
            "DM_BOOKS",
            "Homebrew. Examining a bellwax seal requires a wisdom check at difficulty 12.",
        ),
        ("LORE", "Bellwax is the private mark of the falcon guild."),
    ):
        actor = UUID(str(app.extensions["demo_ids"]["actor_id"]))
        book = library.upload(
            world,
            actor,
            UploadMetadata(section=section, title="Bellwax", edition="Homebrew"),
            sample_pdf(text),
        )
        library.index(world, actor, book.id)
    intent = dict(
        goal="Detect tampering in a bellwax seal",
        method="Examine the bellwax edges by candlelight",
        ask_dm=True,
    )
    assert command(player, base, card, ATTEMPT, intent, "request").status_code == 200
    restarted, viewer = fresh_client(tmp_path)
    runner = restarted.extensions["operator_task_runner"]
    runner.provider_reader = None
    runner.provider = None
    assert runner.run_once() == 0
    runner.provider = (
        OpenAICompatibleOperator(
            base_url="http://127.0.0.1:11434/v1",
            model_version=os.environ["TTDM_TEST_OLLAMA_MODEL"],
            runtime_kind="LOCAL_LLM",
            timeout=30,
            token_parameter="max_tokens",
        )
        if live
        else Judge(dict(mode="CHECK", ability="wisdom", difficulty=12))
    )
    assert runner.run_once() == 1
    assert runner.run_once() == 0
    durable, client = player_after_restart(tmp_path, player)
    state = (
        durable.extensions["campaign_operator_tools"].snapshot().states.get(UUID(base["branch_id"]))
    )
    check = latest(state, UUID(run), UUID(card["entity_id"]))
    assert check.source.model_version == runner.provider.model_version
    assert {(r.section, r.page) for r in check.source.references} == {("DM_BOOKS", 2), ("LORE", 2)}
    assert check.threshold == 12 and check.roll.ability == "wisdom"
    personal = client.get(path + "/scene", query_string={"run_id": run}).get_json()["last_check"]
    assert personal["outcome"] == check.outcome and personal["roll"]["total"] == check.roll.total
    assert "falcon" not in str(personal) and "source" not in personal
    assert viewer.get(f"/api/v2/branches/{base['branch_id']}/replay").get_json()["verified"]
    if live:
        print(
            runner.provider.model_version,
            check.roll.ability,
            check.threshold,
            check.roll.total,
            check.outcome,
        )
        for key, goal, method, expected in (
            ("unclear", "Take care of it", "Somehow", "CLARIFY"),
            ("walk", "Move north one step", "Walk one step north on foot", "SUGGEST"),
        ):
            params = dict(goal=goal, method=method, ask_dm=True)
            assert command(client, base, card, ATTEMPT, params, key).status_code == 200
            assert runner.run_once() == 1
            reply = client.get(path + "/scene", query_string={"run_id": run}).get_json()[
                "last_check"
            ]
            print(key, reply["outcome"], reply["message"])
            assert reply["outcome"] == expected and reply["roll"] is None
            if expected == "SUGGEST":
                assert "/move" in reply["message"]
        assert viewer.get(f"/api/v2/branches/{base['branch_id']}/replay").get_json()["verified"]
