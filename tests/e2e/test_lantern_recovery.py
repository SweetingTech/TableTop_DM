"""Opt in on a fresh loopback installation only. Never use an existing save."""

import json
import os
import time
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from playwright.sync_api import expect

from kernel.lantern.game import CAST
from tests.e2e.conftest import BASE_URL

pytestmark = pytest.mark.e2e


def test_explore_with_one_paused_visitor(browser):
    if os.getenv("TTDM_LANTERN_RECOVERY_E2E") != "1":
        pytest.skip("requires an empty disposable Last Lantern installation")
    assert urlsplit(BASE_URL).hostname == "127.0.0.1"
    api = BASE_URL + "/api/v2"
    url = api + "/admin/lantern"
    with browser.new_context() as context:
        request = context.request
        assert request.post(
            api + "/auth/login",
            data={"username": "admin", "password": os.environ["TTDM_LANTERN_TEST_PASSWORD"]},
        ).ok

        def table():
            reply = request.get(url)
            assert reply.ok
            return reply.json()

        initial = table()
        assert initial["enabled"] and not initial.get("id")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE_URL + "/v2/admin")
        panel = page.get_by_role("region", name="The Last Lantern")

        def click(name):
            page.get_by_role("button", name=name, exact=True).click(timeout=90_000)

        click("Last Lantern")
        click("Rules for everyone")
        panel.get_by_role("combobox", name="Nera", exact=True).select_option("peer")
        live = os.getenv("TTDM_LANTERN_TEST_LOCAL") == "1"
        if live:
            for name in ("DM", "Torren", "Cinder"):
                panel.get_by_role("combobox", name=name, exact=True).select_option("env:ollama")
        panel.get_by_role("checkbox", name="Explore until I call the meeting").check()
        click("Prepare six players")
        expect(panel.get_by_text("Reveal Nera key once")).to_be_visible(timeout=120_000)
        ready = table()
        assert ready["pending"] == ["Nera"] and len(ready["roster"]) == 6
        # Consume the synthetic visitor grant without putting it in the DOM or using it.
        assert request.post(url, data=dict(action="claim", table=ready["id"], seat="Nera")).ok
        page.reload()
        click("Last Lantern")
        click("Start game")
        expect(panel.get_by_role("list", name="Session feed")).to_be_visible(timeout=120_000)
        game = ready["game"]
        seats = request.get(f"{api}/dm/games/{game}/ai-players").json()["items"]
        user = next(row["user_id"] for row in seats if row["display_name"] == "Nera")
        card = uuid5(UUID(user), "ttdm:agent-character")
        scope = ready["scope"]
        world, branch, run = (scope[key] for key in ("world_id", "branch_id", "run_id"))
        entity = uuid5(NAMESPACE_URL, f"tabletop-dm:character-entity:{world}:{card}")
        path = f"{api}/worlds/{world}/branches/{branch}/entities/{entity}/control"

        def control():
            return request.get(path, params={"run_id": run}).json()["control"]

        before = control()
        assert before["driver"] == "A2A"
        pause = request.post(
            path,
            data=dict(
                run_id=run,
                mode="PAUSED",
                expected_epoch=before["epoch"],
                idempotency_key="pause-test-visitor",
            ),
        )
        assert pause.ok
        paused = pause.json()["state"]
        assert paused["mode"] == "PAUSED"
        expect(panel.get_by_text("Nera · Seat unavailable.", exact=False)).to_be_visible(
            timeout=180_000
        )
        baseline = table()
        assert baseline["phase"] == "Explore" and baseline["running"]
        high = max(row["id"] for row in baseline["feed"])
        deadline = time.monotonic() + 180
        # A turn can be pending or a wait. Verify repeated rotation separately
        # from ledger receipts, without forcing any specific player to act.
        scheduled = set()
        revisited = False
        others = set(CAST) - {"Nera"}
        while True:
            current = table()
            assert current["running"] and current["phase"] == "Explore"
            after = [row for row in current["feed"] if row["id"] > high and row["name"] in CAST]
            active = {row["name"] for row in after}
            assert "Nera" not in active
            for name in others:
                if current["status"] in (
                    f"Explore · {name}",
                    f"{name} waited or has no offered action.",
                ):
                    scheduled.add(name)
            if current["status"] == "Waiting for Nera · Explore" and active:
                revisited = True
            if revisited and active | scheduled == others and len(active) >= 2:
                break
            assert time.monotonic() < deadline, (sorted(active), sorted(scheduled), revisited)
            page.wait_for_timeout(400)
        expect(page.get_by_label("Harbor map", exact=True)).to_be_visible()
        click("Pause game")
        expect(panel.get_by_role("button", name="Resume game")).to_be_visible(timeout=90_000)
        final = table()
        assert final["id"] == ready["id"] and final["session"] == baseline["session"]
        assert not final["running"] and final["models"]["Nera"] == "peer"
        assert control() == paused and not errors
        assert all(row["name"] != "Nera" for row in final["feed"])
        if live:
            for name in ("DM", "Torren", "Cinder"):
                assert final["audit"][name]["local"] > 0
        print(
            json.dumps(
                dict(
                    after_warning=sorted(active),
                    scheduled_without_receipt=sorted(scheduled - active),
                    visitor_revisited=revisited,
                    player_events=len(after),
                    ledger_before=baseline["entries"],
                    ledger_after=final["entries"],
                    visitor_mode=paused["mode"],
                    visitor_unchanged=True,
                    visitor_actions=0,
                    local_decisions={
                        name: info["local"] for name, info in final.get("audit", {}).items()
                    },
                    page_errors=len(errors),
                    map_visible=True,
                    host_pause=True,
                ),
                sort_keys=True,
            )
        )
