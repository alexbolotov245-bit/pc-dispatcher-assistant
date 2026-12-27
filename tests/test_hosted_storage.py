import pytest
from services import store


def test_remote_transaction_commits_only_changes(monkeypatch):
    calls = []
    def rpc(name, payload):
        calls.append((name, payload))
        if name == "dispatcher_read_v1":
            return {"version": 7, "data": {"workers": []}}
        return True
    monkeypatch.setenv("DISPATCHER_STORAGE_SECRET", "test-only")
    monkeypatch.setattr(store, "storage_rpc", rpc)
    with store.transaction() as state:
        assert state["workers"] == []
    assert len(calls) == 1
    with store.transaction() as state:
        state["workers"].append({"id": "test"})
    assert calls[-1][1]["p_version"] == 7
    assert calls[-1][1]["p_data"]["workers"] == [{"id": "test"}]


def test_remote_transaction_rejects_stale_write(monkeypatch):
    monkeypatch.setenv("DISPATCHER_STORAGE_SECRET", "test-only")
    monkeypatch.setattr(store, "storage_rpc", lambda name, payload:
                        {"version": 1, "data": {}} if name == "dispatcher_read_v1" else False)
    with pytest.raises(store.StorageConflict):
        with store.transaction() as state:
            state["changed"] = True


def test_remote_transaction_does_not_commit_on_error(monkeypatch):
    calls = []
    def rpc(name, payload):
        calls.append(name)
        return {"version": 1, "data": {}}
    monkeypatch.setenv("DISPATCHER_STORAGE_SECRET", "test-only")
    monkeypatch.setattr(store, "storage_rpc", rpc)
    with pytest.raises(ValueError):
        with store.transaction() as state:
            state["changed"] = True
            raise ValueError()
    assert calls == ["dispatcher_read_v1"]
