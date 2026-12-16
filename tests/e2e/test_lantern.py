"""Opt-in, no-model end-to-end outing on a disposable loopback installation."""

import os
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from kernel.lantern.game import CAST
from tests.e2e.conftest import BASE_URL

pytestmark = pytest.mark.e2e


def test_portable_lantern_outing(browser):
    if os.getenv("TTDM_LANTERN_E2E") != "1":
        pytest.skip("requires a disposable Last Lantern installation")
    assert urlsplit(BASE_URL).hostname == "127.0.0.1"
    url = BASE_URL + "/api/v2/admin/lantern"
    with browser.new_context(viewport={"width": 1280, "height": 830}) as context:
        login = context.request.post(
            BASE_URL + "/api/v2/auth/login",
            data={"username": "admin", "password": os.environ["TTDM_LANTERN_TEST_PASSWORD"]},
        )
        assert login.ok
        initial = context.request.get(url).json()
        assert initial["enabled"] and initial.get("phase") in (None, "Completed", "Retired")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE_URL + "/v2/admin")
        panel = page.get_by_role("region", name="The Last Lantern")

        def click(label):
            page.get_by_role("button", name=label, exact=True).click(timeout=90_000)

        click("Last Lantern")
        controllers = panel.locator("fieldset").get_by_role("combobox")
        expect(controllers).to_have_count(7)
        options = initial["environment"]
        assert [p.input_value() for p in controllers.all()] == [
            options["dm"],
            *([options["player"]] * 6),
        ]
        if options["router"]:
            click("Use six different models")
            seats = [p.input_value() for p in controllers.all()]
            assert len(set(seats[1:])) == 6 and all(v.startswith("openrouter:") for v in seats[1:])
            assert seats[0] == options["dm"]
        click("Rules for everyone")
        assert all(p.input_value() == "rules" for p in controllers.all())
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        click("Prepare six players")
        expect(panel.get_by_role("button", name="Start game")).to_be_visible(timeout=90_000)
        click("Expand map")
        chart = page.get_by_label("Harbor map", exact=True)
        expect(chart).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        click("Exit full screen")
        click("Start game")
        expect(panel.get_by_role("list", name="Session feed")).to_be_visible(timeout=60_000)
        click("Pause game")
        expect(panel.get_by_role("button", name="Resume game")).to_be_visible(timeout=60_000)
        before = context.request.get(url).json()
        assert not before["running"] and len(before["roster"]) == 6
        page.reload()
        click("Last Lantern")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 1280, "height": 830})
        click("Resume game")
        sheet = panel.get_by_text("Session sheet", exact=True)
        expect(sheet).to_be_visible(timeout=540_000)
        sheet.click()
        expect(panel.get_by_text("Download sheet", exact=True)).to_be_visible()
        final = context.request.get(url).json()
        assert final["id"] == before["id"] and final["phase"] == "Completed"
        assert {p["name"] for p in final["roster"]} == set(CAST)
        assert all((p["x"], p["y"]) == (0, 0) for p in final["roster"])
        assert "All 6 travellers returned" in final["sheet"]
        assert final["sheet"].count("arrival #") == 6
        feed = final["feed"]
        assert [e["id"] for e in feed] == sorted({e["id"] for e in feed})
        assert all(
            any(
                e["name"] == n
                and "East Causeway" in e["text"]
                and e["kind"] == "tabletop.spatial.move"
                for e in feed
            )
            for n in CAST
        )
        assert sum(e["name"] == "Mira" for e in feed) == 1

        click("Context")
        expect(panel.get_by_role("heading", name="Right now", exact=True)).to_be_visible()
        click("Ledger")
        search = panel.get_by_label("Search transcript", exact=True)
        welcome = next(e["text"] for e in feed if e["name"] == "Mira")
        search.fill("Mira")
        expect(panel.get_by_text(welcome, exact=False).first).to_be_visible()
        search.fill("impossible-search-phrase")
        expect(panel.get_by_text(welcome, exact=False)).to_have_count(0)

        click("Replay")
        slider = panel.get_by_role("slider", name="Replay position")
        roster = panel.get_by_role("group", name="Company roster")
        expect(slider).to_have_value("0")
        expect(roster).to_contain_text(str(CAST["Nera"][-1]))
        slider.press("End")
        expect(roster).to_contain_text("(0, 0)")
        expect(roster).not_to_contain_text(str(CAST["Nera"][-1]))
        slider.press("Home")
        expect(roster).to_contain_text(str(CAST["Nera"][-1]))
        click("Live")
        expect(slider).not_to_be_visible()
        expect(roster).to_contain_text("(0, 0)")
        expect(chart).to_be_visible()
        # Scrubbing is purely a read. It cannot restart the director or move any seat.
        after = context.request.get(url).json()
        assert not after["running"] and after["phase"] == "Completed"
        assert after["roster"] == final["roster"] and after["feed"] == feed
        # Only the explicit control starts new play. No test code chooses a player action.
        click("Continue adventure")
        expect(panel.get_by_text("Previous session sheet", exact=True)).to_be_visible()
        expect(panel.get_by_role("button", name="Pause game")).to_be_visible()
        for _ in range(90):
            next_state = context.request.get(url).json()
            if next_state["entries"] > final["entries"]:
                break
            page.wait_for_timeout(1000)
        assert next_state["entries"] > final["entries"]
        assert next_state["phase"] == "Explore" and next_state["chapter"] == 2
        assert next_state["session"] != final["session"]
        assert next_state["previous_sheet"] == final["sheet"]
        for key in ("game", "id", "scope", "models"):
            assert next_state[key] == final[key]
        click("Pause game")
        expect(panel.get_by_role("button", name="Resume game")).to_be_visible(timeout=60_000)
        stale = dict(action="continue", table=final["id"], session=final["session"])
        assert context.request.post(url, data=stale).status == 409
        assert context.request.post(url, data={**stale, "action": "hour"}).status == 409
        click("Play for one hour")
        expect(panel.get_by_text("Automatic pause at", exact=False)).to_be_visible(timeout=60_000)
        click("Pause game")
        expect(panel.get_by_role("button", name="Resume game")).to_be_visible(timeout=60_000)
        assert "pause_at" not in context.request.get(url).json()
        click("Call the causeway meeting")
        expect(sheet).to_be_visible(timeout=540_000)
        second = context.request.get(url).json()
        assert second["phase"] == "Completed" and second["sheet"].count("arrival #") == 6
        assert second["sheet"] != final["sheet"]
        assert all((p["x"], p["y"]) == (0, 0) for p in second["roster"])
        assert sum(e["name"] == "Mira" and e["text"] == welcome for e in second["feed"]) == 1
        # The new chapter can announce work without repeating the first welcome.
        assert any(
            e["id"] > feed[-1]["id"] and "The drowned bell" in e["text"] for e in second["feed"]
        )
        old = context.request.get(url, params={"replay": final["id"], "cursor": 0}).json()
        assert old["total"] == second["entries"]
        assert old["events"][0]["id"] == feed[0]["id"]
        # A fresh table must not destroy the playable save for the first.
        click("Rules for everyone")
        click("Prepare six players")
        expect(panel.get_by_role("button", name="Start game")).to_be_visible(timeout=90_000)
        page.once("dialog", lambda dialog: dialog.accept())
        click("Retire director")
        panel.get_by_text("Saved tables", exact=True).click()
        panel.get_by_role("button", name="Load table", exact=True).first.click()
        expect(panel.get_by_role("button", name="Continue adventure")).to_be_visible()
        restored = context.request.get(url).json()
        assert not restored["running"] and restored["session"] == second["session"]
        assert restored["sheet"] == second["sheet"] and restored["feed"] == second["feed"]
        assert not errors


def test_shipment(browser):
    if os.getenv("TTDM_LANTERN_E2E") != "1":
        pytest.skip("requires a disposable Last Lantern installation")
    assert urlsplit(BASE_URL).hostname == "127.0.0.1"
    url = BASE_URL + "/api/v2/admin/lantern"
    with browser.new_context() as context:
        assert context.request.post(
            BASE_URL + "/api/v2/auth/login",
            data={"username": "admin", "password": os.environ["TTDM_LANTERN_TEST_PASSWORD"]},
        ).ok
        initial = context.request.get(url).json()
        assert initial["enabled"] and not initial["running"]
        if initial.get("phase") in (None, "Completed", "Retired"):
            assert context.request.post(
                url,
                data=dict(
                    action="new",
                    table=initial.get("id", ""),
                    models=dict.fromkeys(["DM", *CAST], "rules"),
                    free=True,
                ),
            ).ok
        page = context.new_page()
        page.goto(BASE_URL + "/v2/admin")

        def click(label):
            page.get_by_role("button", name=label, exact=True).click(timeout=90000)

        click("Last Lantern")
        if initial.get("phase") != "Explore":
            click("Start game")
            expect(page.get_by_text("Explore", exact=True).first).to_be_visible(timeout=120000)
            click("Pause game")
        expect(page.get_by_role("button", name="Play The Missing Shipment")).to_be_visible(
            timeout=30000
        )
        before = context.request.get(url).json()
        assert set(before["models"].values()) == {"rules"} and not before["running"]
        assert (
            context.request.post(
                url, data=dict(action="shipment", table=before["id"], session="unknown")
            ).status
            == 409
        )
        click("Play The Missing Shipment")
        expect(page.get_by_text("Automatic pause at", exact=False)).to_be_visible(timeout=30000)
        for _ in range(390):
            after = context.request.get(url).json()
            if not after["running"]:
                break
            page.wait_for_timeout(2000)
        assert not after["running"] and "Mira paid" in after["status"], after["status"]
        assert after["session"] != before["session"] and after["models"] == before["models"]
        assert after["scope"] == before["scope"] and after["game"] == before["game"]
        assert after["phase"] == "Explore" and "pause_at" not in after
        events = [row for row in after["feed"] if row["id"] > before["feed"][-1]["id"]]
        assert not any("quest" in row["kind"] for row in events)
        work = [row for row in events if row["kind"] == "tabletop.shipment.act"]
        assert len({row["name"] for row in work}) > 1
        assert any("broken wheel" in row["text"] for row in work)
        assert sum("paid one gold" in row["text"] for row in work) == 1
        assert (
            context.request.post(
                url, data=dict(action="shipment", table=before["id"], session=before["session"])
            ).status
            == 409
        )
