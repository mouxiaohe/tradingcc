import logging
import os
import shutil
import tempfile

logging.disable(logging.CRITICAL)

from tradingcc.task_system.task import Task, TaskStore
from tradingcc.task_system.recovery import reset_interrupted_tasks, load_pending_tasks


def make_temp_dir():
    return tempfile.mkdtemp(prefix="task_system_test_")


def cleanup(d):
    if os.path.exists(d):
        shutil.rmtree(d)


# ── Group A: TaskStore CRUD ──

# Test 1: create task sets timestamps
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    task = Task(id="t1", subject="测试任务")
    created = store.create(task)
    assert created.created_at != ""
    assert created.updated_at != ""
    assert created.status == "pending"
    print("Test 1 PASS: create task sets timestamps")
finally:
    cleanup(d)


# Test 2: duplicate ID raises ValueError
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="第一个"))
    try:
        store.create(Task(id="t1", subject="重复"))
        assert False, "should raise"
    except ValueError:
        pass
    print("Test 2 PASS: duplicate ID raises ValueError")
finally:
    cleanup(d)


# Test 3: empty ID raises ValueError
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    try:
        store.create(Task(id="", subject="空ID"))
        assert False, "should raise"
    except ValueError:
        pass
    print("Test 3 PASS: empty ID raises ValueError")
finally:
    cleanup(d)


# Test 4: get returns task after creation
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="读取测试"))
    got = store.get("t1")
    assert got is not None
    assert got.subject == "读取测试"
    print("Test 4 PASS: get returns task after creation")
finally:
    cleanup(d)


# Test 5: get returns None for nonexistent
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    assert store.get("nonexistent") is None
    print("Test 5 PASS: get returns None for nonexistent")
finally:
    cleanup(d)


# Test 6: list returns all tasks
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="任务1"))
    store.create(Task(id="t2", subject="任务2"))
    all_tasks = store.list()
    assert len(all_tasks) == 2
    print("Test 6 PASS: list returns all tasks")
finally:
    cleanup(d)


# Test 7: list with status_filter
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="任务1"))
    store.create(Task(id="t2", subject="任务2"))
    store.claim_task("t1", "agent_a")
    pending = store.list(status_filter="pending")
    in_progress = store.list(status_filter="in_progress")
    assert len(pending) == 1
    assert pending[0].id == "t2"
    assert len(in_progress) == 1
    assert in_progress[0].id == "t1"
    print("Test 7 PASS: list with status_filter")
finally:
    cleanup(d)


# Test 8: update modifies and persists
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    task = store.create(Task(id="t1", subject="更新测试"))
    task.description = "新描述"
    assert store.update(task) is True
    got = store.get("t1")
    assert got.description == "新描述"
    print("Test 8 PASS: update modifies and persists")
finally:
    cleanup(d)


# Test 9: update returns False for nonexistent
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    fake = Task(id="ghost", subject="不存在")
    assert store.update(fake) is False
    print("Test 9 PASS: update returns False for nonexistent")
finally:
    cleanup(d)


# ── Group B: claim_task ──

# Test 10: claim pending task with no dependencies
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="认领测试"))
    result = store.claim_task("t1", "agent_a")
    assert result == "ok"
    got = store.get("t1")
    assert got.status == "in_progress"
    assert got.owner == "agent_a"
    print("Test 10 PASS: claim pending task -> ok")
finally:
    cleanup(d)


# Test 11: claim nonexistent task
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    result = store.claim_task("ghost", "agent_a")
    assert result == "not_found"
    print("Test 11 PASS: claim nonexistent -> not_found")
finally:
    cleanup(d)


# Test 12: claim already in_progress task
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="已认领"))
    store.claim_task("t1", "agent_a")
    result = store.claim_task("t1", "agent_b")
    assert result == "not_pending"
    print("Test 12 PASS: claim in_progress -> not_pending")
finally:
    cleanup(d)


# Test 13: claim completed task
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="已完成"))
    store.claim_task("t1", "agent_a")
    store.complete_task("t1", "agent_a", "done")
    result = store.claim_task("t1", "agent_b")
    assert result == "not_pending"
    print("Test 13 PASS: claim completed -> not_pending")
finally:
    cleanup(d)


# Test 14: claim blocked task (dependency not completed)
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="dep", subject="前置任务"))
    store.create(Task(id="t1", subject="被阻塞", blocked_by=["dep"]))
    result = store.claim_task("t1", "agent_a")
    assert result == "blocked"
    print("Test 14 PASS: claim blocked -> blocked")
finally:
    cleanup(d)


# Test 15: claim task whose dependency IS completed
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="dep", subject="前置任务"))
    store.create(Task(id="t1", subject="下游任务", blocked_by=["dep"]))
    store.claim_task("dep", "agent_a")
    store.complete_task("dep", "agent_a", "done")
    result = store.claim_task("t1", "agent_b")
    assert result == "ok"
    print("Test 15 PASS: claim with dependency completed -> ok")
finally:
    cleanup(d)


# ── Group C: complete_task ──

# Test 16: complete in_progress task
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="完成测试"))
    store.claim_task("t1", "agent_a")
    res = store.complete_task("t1", "agent_a", "结果文本")
    assert res["status"] == "ok"
    got = store.get("t1")
    assert got.status == "completed"
    assert got.result == "结果文本"
    print("Test 16 PASS: complete in_progress -> ok")
finally:
    cleanup(d)


# Test 17: complete with wrong owner
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="owner测试"))
    store.claim_task("t1", "agent_a")
    res = store.complete_task("t1", "agent_b", "wrong")
    assert res["status"] == "wrong_owner"
    print("Test 17 PASS: complete wrong owner -> wrong_owner")
finally:
    cleanup(d)


# Test 18: complete a pending task
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="未认领"))
    res = store.complete_task("t1", "agent_a", "result")
    assert res["status"] == "not_in_progress"
    print("Test 18 PASS: complete pending -> not_in_progress")
finally:
    cleanup(d)


# Test 19: complete unlocks downstream tasks
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="前置"))
    store.create(Task(id="t2", subject="下游1", blocked_by=["t1"]))
    store.create(Task(id="t3", subject="下游2", blocked_by=["t1"]))
    store.claim_task("t1", "agent_a")
    res = store.complete_task("t1", "agent_a", "done")
    assert res["status"] == "ok"
    assert sorted(res["unblocked"]) == ["t2", "t3"]
    print("Test 19 PASS: complete unlocks downstream tasks")
finally:
    cleanup(d)


# Test 20: complete with no downstream dependents
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="独立任务"))
    store.claim_task("t1", "agent_a")
    res = store.complete_task("t1", "agent_a", "done")
    assert res["status"] == "ok"
    assert res["unblocked"] == []
    print("Test 20 PASS: complete with no downstream -> empty unblocked")
finally:
    cleanup(d)


# Test 21: multi-dependency unlock (only unlocks when ALL deps completed)
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="a", subject="前置A"))
    store.create(Task(id="b", subject="前置B"))
    store.create(Task(id="c", subject="下游", blocked_by=["a", "b"]))
    store.claim_task("a", "agent_a")
    res1 = store.complete_task("a", "agent_a", "done")
    assert "c" not in res1["unblocked"]  # b not yet completed
    store.claim_task("b", "agent_b")
    res2 = store.complete_task("b", "agent_b", "done")
    assert "c" in res2["unblocked"]  # now both done
    print("Test 21 PASS: multi-dependency unlock only when ALL completed")
finally:
    cleanup(d)


# ── Group D: Recovery ──

# Test 22: reset_interrupted_tasks with no in_progress
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="pending任务"))
    reset_ids = reset_interrupted_tasks(store)
    assert reset_ids == []
    print("Test 22 PASS: reset with no in_progress -> empty")
finally:
    cleanup(d)


# Test 23: reset_interrupted_tasks resets in_progress to pending
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="中断任务"))
    store.claim_task("t1", "agent_a")
    assert store.get("t1").status == "in_progress"

    reset_ids = reset_interrupted_tasks(store)
    assert "t1" in reset_ids

    got = store.get("t1")
    assert got.status == "pending"
    assert got.owner == ""
    assert got.result == ""
    print("Test 23 PASS: reset_interrupted_tasks resets in_progress -> pending")
finally:
    cleanup(d)


# Test 24: load_pending_tasks returns pending + in_progress
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="pending"))
    store.create(Task(id="t2", subject="in_progress"))
    store.create(Task(id="t3", subject="completed"))
    store.claim_task("t2", "agent_a")
    store.claim_task("t3", "agent_b")
    store.complete_task("t3", "agent_b", "done")

    pending = load_pending_tasks(store)
    ids = [t.id for t in pending]
    assert "t1" in ids
    assert "t2" in ids
    assert "t3" not in ids
    print("Test 24 PASS: load_pending_tasks returns pending + in_progress only")
finally:
    cleanup(d)


# Test 25: load_pending_tasks sorted by created_at
d = make_temp_dir()
try:
    store = TaskStore(base_dir=d)
    store.create(Task(id="t1", subject="先创建"))
    import time
    time.sleep(0.01)
    store.create(Task(id="t2", subject="后创建"))

    pending = load_pending_tasks(store)
    assert pending[0].id == "t1"
    assert pending[1].id == "t2"
    print("Test 25 PASS: load_pending_tasks sorted by created_at")
finally:
    cleanup(d)


print("\n全部 25 个测试通过!")
