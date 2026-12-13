import pytest

from kernel.api.app import create_app
from tests.unit.kernel.test_hosted_access import configure_table, exercise_access, exercise_capacity

pytestmark = pytest.mark.integration


def test_hosted_access_restart_and_two_server_last_seat(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("DATABASE_URL", isolated_integration_stack.database_url)
    app, admin, world = configure_table(monkeypatch, tmp_path)
    sessions, co = exercise_access(app, admin, world)
    restarted = create_app(artifact_root=tmp_path)
    former = restarted.test_client()
    former.set_cookie("ttdm_session", co.get_cookie("ttdm_session").value)
    assert former.get(sessions).status_code == 403
    host = restarted.test_client()
    host.environ_base.update(admin.environ_base)
    assert host.get(sessions).get_json()["items"][0]["dm_notes"] == "Private twist"
    exercise_capacity(app, restarted, admin, world)
