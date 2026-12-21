"""One A2A request can have many reads, all separated by real transaction boundaries."""

from uuid import uuid4

import pytest

from kernel.database import scoped_connections, transaction

pytestmark = pytest.mark.integration


def test_peer_reuse_is_request_local_and_preserves_fresh_transactions(integration_stack):
    dsn = integration_stack.database_url
    actor, other = uuid4(), uuid4()
    with scoped_connections():
        with transaction(actor_id=actor, dsn=dsn, isolation="REPEATABLE READ") as first:
            with first.cursor() as cur:
                cur.execute("SELECT set_config('app.lantern_probe', 'private', false)")
                cur.execute("SELECT txid_current()")
                txid = cur.fetchone()[0]
            with transaction(actor_id=actor, dsn=dsn) as nested:
                assert nested is not first
        with transaction(actor_id=actor, dsn=dsn) as next_read:
            with next_read.cursor() as cur:
                cur.execute(
                    "SELECT txid_current(), current_setting('app.actor_id'), "
                    "current_setting('app.lantern_probe', true), "
                    "current_setting('transaction_isolation')"
                )
                current, who, probe, isolation = cur.fetchone()
                assert current != txid and who == str(actor)
                assert not probe and isolation == "read committed"
        with transaction(actor_id=actor, dsn=dsn) as again:
            assert again is next_read
        with transaction(actor_id=other, dsn=dsn) as separate:
            assert separate is not again
            with separate.cursor() as cur:
                cur.execute("SELECT current_setting('app.actor_id')")
                assert cur.fetchone()[0] == str(other)
        with transaction(dsn=dsn) as anonymous, anonymous.cursor() as cur:
            cur.execute("SELECT current_setting('app.actor_id',true)")
            assert not cur.fetchone()[0]
        with pytest.raises(RuntimeError, match="rollback"):
            with transaction(actor_id=actor, dsn=dsn) as failed:
                assert failed is again
                raise RuntimeError("rollback")
        assert failed.closed
        with transaction(actor_id=actor, dsn=dsn) as last:
            assert last is not failed
    assert first.closed and nested.closed and last.closed and separate.closed and anonymous.closed


def test_peer_scope_closes_even_on_interruption(integration_stack):
    with pytest.raises(ValueError, match="interrupted"), scoped_connections():
        with transaction(dsn=integration_stack.database_url) as conn:
            assert not conn.closed
        raise ValueError("interrupted")
    assert conn.closed
