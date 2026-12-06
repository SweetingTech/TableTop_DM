from __future__ import annotations

import io
import os

import pytest
from pypdf import PdfWriter
from pypdf.constants import PageLabelStyle
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from redis import Redis
from rq import Queue, SimpleWorker
from rq.timeouts import JobTimeoutException

from kernel import reference_library
from kernel.reference_library import QUEUE
from tests.integration.test_operator_planning import OperatorFixture, natural
from tests.integration.test_operator_tasks import submit_task, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare

pytestmark = pytest.mark.integration


def sample_pdf(text: str) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=600)
    page = writer.add_blank_page(width=600, height=600)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    ),
                }
            ),
        }
    )
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 36 500 Td ({text}) Tj ET".encode())
    page.replace_contents(content)
    writer.set_page_label(1, 1, style=PageLabelStyle.DECIMAL, start=15)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_private_pdf_upload_search_and_operator_plan_survive_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    redis_url = os.environ["TTDM_TEST_REDIS_URL"]
    monkeypatch.setenv("REDIS_URL", redis_url)
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    app, (admin, player, card, path, _, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    root = f"/api/v2/worlds/{scope['world_id']}/library"
    rules = sample_pdf("Bellwax spells take fifteen seconds to cast.")
    lore = sample_pdf("The Last Lantern keeps Bellwax under the cellar stairs.")

    def upload(client, section, title, pdf):
        return client.post(
            root + "/documents",
            data={
                "section": section,
                "title": title,
                "edition": "Last Lantern homebrew",
                "pdf": (io.BytesIO(pdf), "reference.pdf"),
            },
        )

    assert upload(player, "DM_BOOKS", "Secret homebrew", rules).status_code == 403
    first = upload(admin, "DM_BOOKS", "Secret homebrew", rules)
    assert first.status_code == 202, first.get_json()
    document = first.get_json()
    assert document["status"] == "QUEUED"
    duplicate = upload(admin, "DM_BOOKS", "Secret homebrew", rules)
    assert duplicate.get_json()["id"] == document["id"]
    assert upload(admin, "LORE", "Salt Road notes", lore).status_code == 202
    connection = Redis.from_url(redis_url)
    worker = SimpleWorker([Queue(QUEUE, connection=connection)], connection=connection)
    assert worker.work(burst=True)

    restarted, viewer = fresh_client(tmp_path)
    rows = viewer.get(root + "/documents").get_json()["items"]
    assert sorted((item["status"], item["page_count"]) for item in rows) == [("READY", 2)] * 2
    found = viewer.post(root + "/search", json={"query": "How does Bellwax work?"})
    assert found.status_code == 200, found.get_json()
    hits = found.get_json()["items"]
    assert {row["citation"]["section"] for row in hits} == {"DM_BOOKS", "LORE"}
    citation = hits[0]["citation"]
    assert (citation["document_id"], citation["page"], citation["printed_page"]) == (
        document["id"],
        2,
        "15",
    )
    source = citation["source_url"].partition("#")[0]
    assert citation["source_url"].endswith("#page=2")
    recovered = viewer.get(source)
    assert recovered.data == rules and "no-store" in recovered.headers["Cache-Control"]
    assert player.get(source).status_code == 403
    assert player.post(root + "/search", json={"query": "Bellwax"}).status_code == 403
    assert "Bellwax" not in player.get(path + "/context").get_data(as_text=True)

    other = viewer.post("/api/v2/worlds", json={"name": "Unrelated lamp world"}).get_json()
    foreign_root = f"/api/v2/worlds/{other['world_id']}/library"
    assert viewer.get(foreign_root + f"/documents/{document['id']}/source").status_code == 404
    assert (
        viewer.post(foreign_root + "/search", json={"query": "Bellwax"}).get_json()["items"] == []
    )

    world_grant(viewer, scope)
    provider = OperatorFixture({"steps": [{"tool": "world.inspect"}]})
    runner = restarted.extensions["operator_task_runner"]
    runner.provider = provider
    outcome = {"conditions": [{"kind": "BODY_ALIVE", "entity_id": card["entity_id"]}]}
    task = submit_task(
        viewer, scope, natural(scope, "Check Bellwax casting", "bellwax", outcome=outcome)
    )
    assert runner.run_once() == 1
    request = provider.requests[0]
    assert request.facts["canonical_branch_id"] == scope["branch_id"]
    assert request.references[0].citation.model_dump(mode="json") == citation
    record = viewer.get(f"{task_path(scope)}/{task['task_id']}").get_json()
    assert record["progress"]["plan"]["reference_sources"][0] == citation


def test_index_job_timeout_publishes_a_terminal_document_status(
    isolated_integration_stack, monkeypatch, tmp_path
):
    redis_url = isolated_integration_stack.redis_url
    monkeypatch.setenv("REDIS_URL", redis_url)
    _, (admin, _, _, _, _, _, scope) = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    root = f"/api/v2/worlds/{scope['world_id']}/library"
    response = admin.post(
        root + "/documents",
        data={
            "title": "Interruptible reference",
            "section": "DM_BOOKS",
            "pdf": (io.BytesIO(sample_pdf("Slow private content.")), "reference.pdf"),
        },
    )
    assert response.status_code == 202, response.get_json()

    def timed_out(_pdf):
        raise JobTimeoutException("test timeout")

    monkeypatch.setattr(reference_library, "page_chunks", timed_out)
    connection = Redis.from_url(redis_url)
    assert SimpleWorker([Queue(QUEUE, connection=connection)], connection=connection).work(
        burst=True
    )
    (document,) = admin.get(root + "/documents").get_json()["items"]
    assert (document["status"], document["failure"], document["page_count"]) == (
        "FAILED",
        "index_timeout",
        None,
    )
