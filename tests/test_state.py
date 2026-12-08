import pytest

from src.state import CyclicGraphError, check_acyclic, diff_tasks


def _task(id, depends_on=(), status="pending"):
    return {"id": id, "description": id, "owner": "analyst", "depends_on": list(depends_on), "status": status}


def test_acyclic_graph_passes():
    tasks = [_task("a"), _task("b", ["a"]), _task("c", ["a", "b"])]
    check_acyclic(tasks)  # should not raise


def test_direct_cycle_rejected():
    tasks = [_task("a", ["b"]), _task("b", ["a"])]
    with pytest.raises(CyclicGraphError):
        check_acyclic(tasks)


def test_self_cycle_rejected():
    tasks = [_task("a", ["a"])]
    with pytest.raises(CyclicGraphError):
        check_acyclic(tasks)


def test_unknown_dependency_rejected():
    tasks = [_task("a", ["ghost"])]
    with pytest.raises(CyclicGraphError):
        check_acyclic(tasks)


def test_diff_tasks_reports_added_dropped_and_status_changed():
    old = [_task("a"), _task("b")]
    new = [_task("a", status="done"), _task("c")]
    d = diff_tasks(old, new)
    assert d["added"] == ["c"]
    assert d["dropped"] == ["b"]
    assert d["status_changed"] == ["a"]
