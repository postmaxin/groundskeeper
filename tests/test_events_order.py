"""Store.events() lists the newest first, even when two events share a timestamp (time.time() can repeat on
Windows)."""
from unittest import mock

from app.store import Store


def test_events_in_the_same_clock_tick_keep_their_order(tmp_path):
    store = Store(str(tmp_path))
    with mock.patch("app.store.time.time", return_value=1000.0):
        for i in range(20):
            store.event("test", f"event {i}")
    assert [e["detail"] for e in store.events()] == [f"event {i}" for i in reversed(range(20))]
