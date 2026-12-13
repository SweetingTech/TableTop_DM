from __future__ import annotations

import io
import secrets
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from playwright.sync_api import expect
from redis import Redis
from rq import Queue, SimpleWorker
from werkzeug.serving import make_server

from domains.tabletop.campaign.operator.principal import principal_id
from kernel.api.app import create_app
from kernel.reference_library import QUEUE, ReferenceLibrary
from tests.e2e.test_roster_assignment_isolated import _player
from tests.e2e.test_scene_refresh_isolated import _QuietRequests
from tests.integration.conftest import isolated_integration_stack  # noqa: F401
from tests.integration.test_operator_tasks import world_grant
from tests.integration.test_reference_library import sample_pdf
from tests.unit.kernel.test_character_binding_api import accept_player_seat
from tests.unit.kernel.test_world_time import api_command

pytestmark = pytest.mark.e2e


def test_last_lantern_split_plays_while_references_are_pending(
    browser,
    isolated_integration_stack,  # noqa: F811
    monkeypatch,
    tmp_path,
):
    stack = isolated_integration_stack
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("DATABASE_URL", stack.database_url)
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", token)
    app = create_app(artifact_root=tmp_path)
    admin = app.test_client()
    admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = token
    world = admin.post("/api/v2/worlds", json={"name": "The Last Lantern split"}).get_json()
    scope = {
        "world_id": world["world_id"],
        "branch_id": world["canonical_branch_id"],
        "run_id": world["current_run_id"],
    }
    game = admin.post(
        "/api/v2/dm/games",
        json={
            "world_id": scope["world_id"],
            "name": "Last Lantern table",
        },
    ).get_json()
    game_path = f"/api/v2/dm/games/{game['game_id']}"
    cast = {}
    for name in ("Nera", "Torren", "Lark", "Serev"):
        user, card, client = _player(admin, app, scope["world_id"], uuid.uuid4().hex[:10], name)
        assert (
            admin.put(
                f"/api/v2/admin/users/{user}/worlds/{scope['world_id']}/roles",
                json={"roles": ["PLAYER"]},
            ).status_code
            == 200
        )
        accept_player_seat(admin, client, game["game_id"], user)
        seated = admin.put(
            game_path + "/members",
            json={
                "user_id": user,
                "character_id": card["character_id"],
                "membership_role": "PLAYER",
            },
        )
        assert seated.status_code == 200, seated.get_json()
        (bound,) = client.get("/api/v2/player/characters").get_json()["items"]
        cast[name] = (client, bound["entity_id"])
    assert admin.patch(game_path, json={"status": "LIVE"}).status_code == 200

    quay, smithy, clinic = (str(uuid.uuid4()) for _ in range(3))
    # Place the party at the three authored scene locations after the pub departure.
    split = {
        "schema_version": 1,
        "campaign_id": str(uuid.uuid4()),
        "title": "The Last Lantern",
        "locations": [
            {"name": "Quay", "zone_id": quay},
            {"name": "Smithy", "zone_id": smithy},
            {"name": "Clinic", "zone_id": clinic},
        ],
        "placements": [
            {"entity_id": cast[name][1], "zone_id": zone, "x": x, "y": 1}
            for name, zone, x in (
                ("Nera", quay, 1),
                ("Torren", smithy, 1),
                ("Lark", clinic, 1),
                ("Serev", clinic, 2),
            )
        ],
    }
    api_command(admin, scope, "tabletop.campaign.setup", {"definition": split}, "pub-split")
    world_grant(admin, scope)
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": 0,
            "executor_actor_id": str(principal_id(uuid.UUID(scope["world_id"]))),
            "paused": True,
            "wall_time": datetime.now(UTC).isoformat(),
        },
        "pub-clock",
    )
    clock = f"/api/v2/worlds/{scope['world_id']}/branches/{scope['branch_id']}/clock"
    second = admin.get(clock).get_json()["clock"]["seconds"]

    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=_QuietRequests)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    base = f"http://127.0.0.1:{server.server_port}"
    pages = {}
    contexts = []
    responses = {name: [] for name in cast}
    lines = {
        "Nera": "Someone is watching the quay.",
        "Torren": "I need the double headed axe reinforced.",
        "Lark": "We are looking for a healer.",
        "Serev": "The crew disappeared below the sluice.",
    }
    try:
        for name, (client, body) in cast.items():
            context = browser.new_context()
            contexts.append(context)
            context.add_cookies(
                [
                    {
                        "name": "ttdm_session",
                        "value": client.get_cookie("ttdm_session").value,
                        "domain": "127.0.0.1",
                        "path": "/",
                    }
                ]
            )
            page = context.new_page()
            pages[name] = page

            def capture(response, character=name):
                if response.url.endswith("/api/v2/commands") and response.request.method == "POST":
                    responses[character].append(response)

            page.on("response", capture)
            page.goto(base + "/v2/game")
            viewpoint = (
                page.locator("label").filter(has_text="Embodied viewpoint").locator("select")
            )
            viewpoint.select_option(body)
            page.get_by_label("Command or dialogue", exact=True).fill(lines[name])
            expect(page.get_by_role("button", name="Send proposal", exact=True)).to_be_enabled()

        when = int(time.time() * 1000) + 1200
        for page in pages.values():
            page.get_by_role("button", name="Send proposal", exact=True).evaluate(
                "(button, at) => setTimeout(() => button.click(), Math.max(0, at - Date.now()))",
                when,
            )
        for name, page in pages.items():
            expect(page.get_by_label("Command or dialogue", exact=True)).to_have_value(
                "", timeout=15000
            )
            (response,) = responses[name]
            assert response.status == 200, response.json()
            assert response.json()["event"]["embodied_entity_id"] == cast[name][1]
        assert admin.get(clock).get_json()["clock"]["seconds"] == second
        expect(pages["Lark"].get_by_text(lines["Serev"], exact=False).first).to_be_visible(
            timeout=12000
        )
        expect(pages["Serev"].get_by_text(lines["Lark"], exact=False).first).to_be_visible(
            timeout=12000
        )
        for name in ("Nera", "Torren"):
            assert lines["Lark"] not in pages[name].locator("body").inner_text()
            assert lines["Serev"] not in pages[name].locator("body").inner_text()

        library_path = f"/api/v2/worlds/{scope['world_id']}/library"
        for section, title, passage in (
            ("DM_BOOKS", "Bellwax rules", "Bellwax spells take fifteen seconds to cast."),
            ("LORE", "Bellwax lore", "Bellwax is kept at the Last Lantern."),
        ):
            uploaded = admin.post(
                library_path + "/documents",
                data={
                    "section": section,
                    "title": title,
                    "pdf": (io.BytesIO(sample_pdf(passage)), "reference.pdf"),
                },
            )
            assert uploaded.status_code == 202, uploaded.get_json()
        connection = Redis.from_url(stack.redis_url)
        assert SimpleWorker([Queue(QUEUE, connection=connection)], connection=connection).work(
            burst=True
        )
        rules_waiting = threading.Event()
        lore_finished = threading.Event()
        release_rules = threading.Event()
        search_section = ReferenceLibrary._search_section

        def hold_rules(library, world, actor, query, section, limit):
            if section == "DM_BOOKS":
                rules_waiting.set()
                assert release_rules.wait(timeout=30)
            rows = search_section(library, world, actor, query, section, limit)
            if section == "LORE":
                lore_finished.set()
            return rows

        def lookup():
            with app.test_client() as dm:
                dm.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = token
                return dm.post(library_path + "/search", json={"query": "Bellwax"})

        monkeypatch.setattr(ReferenceLibrary, "_search_section", hold_rules)
        with ThreadPoolExecutor(max_workers=1) as executor:
            lookup_response = executor.submit(lookup)
            try:
                assert rules_waiting.wait(timeout=10)
                assert lore_finished.wait(timeout=10)
                assert not lookup_response.done()
                api_command(
                    admin,
                    scope,
                    "tabletop.clock.configure",
                    {
                        "expected_epoch": 1,
                        "executor_actor_id": str(principal_id(uuid.UUID(scope["world_id"]))),
                        "paused": False,
                        "wall_time": datetime.now(UTC).isoformat(),
                    },
                    "pub-live-clock",
                )
                runner = app.extensions["world_runner"]
                for name, page in pages.items():
                    draft = page.get_by_label("Command or dialogue", exact=True)
                    draft.fill(lines[name] + " Let's keep looking.")
                    page.get_by_role("button", name="Send proposal", exact=True).click()
                    expect(draft).to_have_value("", timeout=10000)
                    assert responses[name][-1].status == 200
                    runner.run_once()
                deadline = time.monotonic() + 6
                while admin.get(clock).get_json()["clock"]["seconds"] < second + 2:
                    assert time.monotonic() < deadline, "the live clock stopped during lookup"
                    runner.run_once()
                    time.sleep(0.1)
                assert not lookup_response.done()
            finally:
                release_rules.set()
            found = lookup_response.result(timeout=10)
        assert found.status_code == 200, found.get_json()
        assert {
            (hit["citation"]["section"], hit["citation"]["printed_page"])
            for hit in found.get_json()["items"]
        } == {("DM_BOOKS", "15"), ("LORE", "15")}
    finally:
        for context in contexts:
            context.close()
        server.shutdown()
        serving.join(timeout=5)
