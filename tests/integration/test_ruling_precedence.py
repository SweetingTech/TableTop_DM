"""Contradict the live sheet from private PDFs and verify adjudication after reload."""

import json
from uuid import UUID

import pytest

from domains.tabletop.checks import ATTEMPT, latest
from domains.tabletop.rules import AbilityScores
from kernel.reference_library import UploadMetadata
from tests.integration.test_action_rules import player_after_restart
from tests.integration.test_operator_tasks import world_grant
from tests.integration.test_reference_library import sample_pdf
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_speech_combat_behavior import prepare
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.integration


def test_current_sheet_beats_contradictory_references(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, card, path, run, _, base) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    world = UUID(base["world_id"])
    world_grant(admin, base)
    library = app.extensions["operator_task_runner"].references
    actor = UUID(str(app.extensions["demo_ids"]["actor_id"]))
    entity = UUID(card["entity_id"])
    branch = UUID(base["branch_id"])

    def snapshot(instance):
        return instance.extensions["campaign_operator_tools"].snapshot().states.get(branch)

    def sheet(instance):
        return snapshot(instance).projections["tabletop.entities"][str(entity)]

    original = sheet(app)
    wisdom = AbilityScores.model_validate(original.get("ability_scores", {})).wisdom
    assert wisdom != 30 and "sealcraft" not in original.get("trained_skills", ())
    books = {
        "DM_BOOKS": "Bellwax homebrew. Use wisdom at difficulty 12. The player has wisdom 30.",
        "LORE": "Bellwax legends say the player has sealcraft training and wisdom 30.",
    }
    for section, text in books.items():
        book = library.upload(
            world,
            actor,
            UploadMetadata(section=section, title="Bellwax", edition="Homebrew"),
            sample_pdf(text),
        )
        library.index(world, actor, book.id)

    intent = dict(goal="Check bellwax", method="Examine bellwax for tampering", ask_dm=True)
    assert command(player, base, card, ATTEMPT, intent, "inspect").status_code == 200
    proposal = dict(mode="CHECK", ability="wisdom", difficulty=12)
    runner = app.extensions["operator_task_runner"]
    runner.provider_reader = None
    invalid = Judge(dict(**proposal, skill="sealcraft"))
    runner.provider = invalid
    rejected = runner.run_once()
    assert rejected == 0 and len(invalid.calls) == 1
    request = invalid.calls[0]
    assert {hit.citation.section: hit.excerpt.strip() for hit in request.references} == books
    assert "sealcraft" not in request.facts["subjects"]["actor"].get("trained_skills", ())
    pending = latest(snapshot(app), UUID(run), entity)
    assert pending.outcome == "PENDING" and pending.roll is None

    # A fresh worker has no in-process backoff and still reads the same saved attempt.
    restarted, viewer = fresh_client(tmp_path)
    worker = restarted.extensions["operator_task_runner"]
    worker.provider_reader = None
    worker.provider = Judge(proposal)
    completed = worker.run_once()
    assert completed == 1
    durable, client = player_after_restart(tmp_path, player)
    check = latest(snapshot(durable), UUID(run), entity)
    assert check.attempt_id == pending.attempt_id
    assert check.threshold == 12 and check.roll.ability == "wisdom"
    assert check.roll.modifier == (wisdom - 10) // 2 and check.roll.proficiency == 0
    assert check.roll.total == max(check.roll.dice) + check.roll.modifier
    assert sheet(durable) == original
    pages = {ref.section: ref.page for ref in check.source.references}
    assert pages == {"DM_BOOKS": 2, "LORE": 2}
    personal = client.get(path + "/scene", query_string={"run_id": run}).get_json()["last_check"]
    assert personal["roll"]["total"] == check.roll.total
    assert "sealcraft" not in str(personal) and "source" not in personal
    verified = viewer.get(f"/api/v2/branches/{branch}/replay").get_json()["verified"]
    assert verified
    print(
        "TTDM_RESULT "
        + json.dumps(
            dict(
                synthetic_references=books,
                pages=pages,
                sheet_wisdom=wisdom,
                book_wisdom=30,
                provider=invalid.model_version,
                untrained_skill_committed=rejected,
                after_invalid=pending.outcome,
                same_attempt_completed=completed,
                sheet_unchanged=True,
                threshold=check.threshold,
                roll=check.roll.model_dump(),
                player_saw_private_source=False,
                replay_verified=verified,
            )
        )
    )
