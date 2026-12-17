"""The real character worker and command ledger preserve a resident's decision."""

import pytest

from tests.integration.test_action_rules import player_after_restart
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_speech_combat_behavior import prepare as prepare_speech
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_npc_agency import checked_speech, leave_for_duty
from tests.unit.kernel.test_party_api import party_scene
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.integration


def test_resident_departure_survives_restart_and_replay(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_LLM_MODE", "mock")
    app, game = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    _, player, card, path, _, _, base = leave_for_duty(app, game)
    _, restored = player_after_restart(tmp_path, player)
    assert party_scene(restored, path)["parties"][0]["member_ids"] == [card["entity_id"]]
    _, admin = fresh_client(tmp_path)
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]


def test_social_delivery_remains_spent_after_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, game = prepare_speech(isolated_integration_stack, monkeypatch, tmp_path)
    _, player, card, _, _, _, base = game
    speech = checked_speech(app, game)
    _, restored = player_after_restart(tmp_path, player)
    retry = command(restored, base, card, "tabletop.dialogue.speak", speech, "later")
    assert retry.status_code == 400
    _, admin = fresh_client(tmp_path)
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
