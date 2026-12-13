import secrets
import threading
import uuid

import pytest
from playwright.sync_api import expect
from redis import Redis
from rq import Queue, SimpleWorker
from werkzeug.serving import make_server

from tests.e2e.test_roster_assignment_isolated import _QuietRequests
from tests.integration.conftest import isolated_integration_stack  # noqa: F401
from tests.integration.test_controller_runner import setup
from tests.integration.test_relationship_snapshot_repairs import fresh_client, snapshot

pytestmark = pytest.mark.e2e


def test_launch_exact_versions_from_browser(
    isolated_integration_stack,  # noqa: F811
    monkeypatch,
    tmp_path,
    browser,
):
    stack = isolated_integration_stack
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    monkeypatch.setenv("TTDM_ARTIFACT_ROOT", str(tmp_path))
    connection = Redis.from_url(stack.redis_url)
    queue = Queue("versions-" + uuid.uuid4().hex, connection=connection)
    monkeypatch.setattr("experiments.scenario_queue.Queue", lambda *a, **kw: queue)
    app, (admin, _, card, _, _, _, _) = setup(stack, monkeypatch, tmp_path)
    checkpoint = snapshot(admin, card["world_id"])["snapshot_id"]
    key = "harbor-" + uuid.uuid4().hex[:8]
    for index, version in enumerate(("1.0.0", "1.1.0", "2.0.0")):
        response = admin.post(
            "/api/v2/scenarios",
            json={
                "scenario_id": key,
                "version": version,
                "name": "Harbor tax",
                "base_snapshot_id": checkpoint,
                "intervention": {
                    "deltas": [
                        {
                            "projection": "tabletop.economy",
                            "operation": "SET",
                            "values": {"tax_percent": 10 + index},
                        }
                    ]
                },
            },
        )
        assert response.status_code == 201
    user = app.test_client()
    assert (
        user.post(
            "/api/v2/auth/login", json={"username": "admin", "password": "admin123"}
        ).status_code
        == 200
    )
    assert (
        user.post(
            "/api/v2/auth/change-password",
            json={"current_password": "admin123", "new_password": secrets.token_urlsafe(26)},
        ).status_code
        == 200
    )
    server = make_server("127.0.0.1", 0, app, request_handler=_QuietRequests)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    ids = []
    errors = []
    try:
        context.add_cookies(
            [
                {
                    "name": "ttdm_session",
                    "value": user.get_cookie("ttdm_session").value,
                    "domain": "127.0.0.1",
                    "path": "/",
                }
            ]
        )
        page = context.new_page()
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(f"http://127.0.0.1:{server.server_port}/v2/scenarios", wait_until="networkidle")
        select = page.get_by_role("combobox", name="Scenario", exact=True)
        page.get_by_label("Cohort size").fill("1")
        page.get_by_label("Seeds").fill("41")
        for version in ("1.1.0", "1.0.0", "2.0.0"):
            select.select_option(key + "@" + version)
            expect(page.get_by_test_id("scenario-results")).to_have_count(0)
            with page.expect_response(
                lambda r: r.url.endswith(f"/scenarios/{key}/run")
            ) as submitted:
                page.get_by_role("button", name="Run scenario", exact=True).press("Enter")
            response = submitted.value
            assert response.request.post_data_json["version"] == version
            assert response.status == 202, response.json().get("error")
            job = response.json()["job"]
            assert job["status"] == "QUEUED"
            if not ids:
                page.wait_for_function(
                    "id => sessionStorage.getItem('ttdm.v2.scenario-job') === id", arg=job["job_id"]
                )
                page.reload(wait_until="networkidle")
                expect(select).to_have_value(key + "@" + version)
            worker = SimpleWorker(
                [queue], connection=connection, name="browser-" + uuid.uuid4().hex
            )
            worker.work(burst=True, logging_level="WARNING")
            result = admin.get("/api/v2/jobs/" + job["job_id"]).get_json()["result"]
            assert result["report"]["scenario_version"] == version
            assert result["report"]["canonical_world_unchanged"]
            ids.append(result["report_id"])
            expect(page.get_by_text(f"Report for {key} · {version}", exact=True)).to_be_visible()
        assert len(set(ids)) == 3
        assert not errors
    finally:
        context.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    _, reader = fresh_client(tmp_path)
    assert [reader.get("/api/v2/reports/" + i).get_json()["scenario_version"] for i in ids] == [
        "1.1.0",
        "1.0.0",
        "2.0.0",
    ]
