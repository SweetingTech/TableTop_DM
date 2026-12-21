"""An unresolved intention, the later ruling and retries survive separate API instances."""

import pytest

from domains.tabletop.checks import ATTEMPT, RESOLVE
from tests.integration.test_action_rules import player_after_restart
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_speech_combat_behavior import prepare
from tests.unit.kernel.test_campaign_operator_tools import accepted_tool, invoke
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.integration


def test_durable_attempt_ruling_late_retry_and_replay(
    isolated_integration_stack, monkeypatch, tmp_path
):
    _, (_, player, card, path, _, target, base) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    intent = dict(
        goal="Get more time to repay a debt", method="Offer a personal guarantee", target_id=target
    )
    response = command(player, base, card, ATTEMPT, intent, "intent")
    assert response.status_code == 200, response.get_json()
    attempt = response.get_json()["result"]["result"]
    assert attempt["outcome"] == "PENDING"
    _, admin = fresh_client(tmp_path)
    pending = accepted_tool(admin, base, "world.inspect", {}, "read")["output"]["pending_checks"]
    assert len(pending) == 1 and pending[0]["attempt_id"] == attempt["attempt_id"]
    terms = dict(
        participant_id=card["entity_id"],
        attempt_id=attempt["attempt_id"],
        mode="CHECK",
        test={"ability": "charisma", "skill": "Bargaining"},
        opposition={"ability": "wisdom"},
    )
    decision = accepted_tool(admin, base, RESOLVE, terms, "decide", command=True)
    _, new_player = player_after_restart(tmp_path, player)
    scene = new_player.get(path + "/scene", query_string={"run_id": base["run_id"]}).get_json()[
        "last_check"
    ]
    assert scene["outcome"] == decision["output"]["outcome"]
    assert scene["roll"] == decision["output"]["roll"]
    assert "opposed_roll" not in scene
    _, new_admin = fresh_client(tmp_path)
    repeated = accepted_tool(new_admin, base, RESOLVE, terms, "decide", command=True)
    assert repeated == decision
    assert invoke(new_admin, base, RESOLVE, terms, "unrelated", command=True).status_code == 400
    replay = new_admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
