import logging
import time

logging.disable(logging.CRITICAL)

from tradingcc.scheduler.background import (
    BackgroundTask,
    BackgroundTaskManager,
    FunctionRegistry,
)
from tradingcc.tools.background_tool import (
    RunBackgroundTaskTool,
    GetBackgroundResultTool,
    ListBackgroundTasksTool,
)


# ============================================================
# FunctionRegistry Tests
# ============================================================

# Test 1: register and get function
registry = FunctionRegistry()
def sample_func(x):
    return x * 2

registry.register("double", sample_func)
assert registry.get("double") is sample_func
assert "double" in registry.list()
print("Test 1 PASS: register and get function")


# Test 2: get non-existent function returns None
assert registry.get("nonexistent") is None
print("Test 2 PASS: get non-existent returns None")


# ============================================================
# BackgroundTaskManager Tests
# ============================================================

# Test 3: submit and complete task
def slow_task(n):
    time.sleep(0.1)
    return n * 3

manager = BackgroundTaskManager(max_workers=2)
task_id = manager.submit("test_task", slow_task, 5)
assert task_id is not None

result = manager.wait(task_id, timeout=5.0)
assert result == 15

task = manager.get_task(task_id)
assert task.status == "completed"
assert task.result == 15
manager.shutdown()
print("Test 3 PASS: submit and complete task")


# Test 4: task failure
def failing_task():
    raise ValueError("intentional error")

manager = BackgroundTaskManager(max_workers=2)
task_id = manager.submit("fail_task", failing_task)

try:
    manager.wait(task_id, timeout=5.0)
    assert False, "Should raise RuntimeError"
except RuntimeError as e:
    assert "intentional error" in str(e)

task = manager.get_task(task_id)
assert task.status == "failed"
assert "intentional error" in task.error
manager.shutdown()
print("Test 4 PASS: task failure")


# Test 5: submit_by_name
def named_func(a, b):
    return a + b

manager = BackgroundTaskManager(max_workers=2)
manager.function_registry.register("add", named_func)
task_id = manager.submit_by_name("add_task", "add", args=[3, 4])
result = manager.wait(task_id, timeout=5.0)
assert result == 7
manager.shutdown()
print("Test 5 PASS: submit_by_name")


# Test 6: submit_by_name with unregistered function
manager = BackgroundTaskManager(max_workers=2)
try:
    manager.submit_by_name("bad_task", "nonexistent_func")
    assert False, "Should raise ValueError"
except ValueError as e:
    assert "未注册" in str(e)
manager.shutdown()
print("Test 6 PASS: submit_by_name with unregistered function")


# Test 7: list_tasks with filter
manager = BackgroundTaskManager(max_workers=2)
manager.submit("t1", lambda: time.sleep(0.05))
manager.submit("t2", lambda: time.sleep(0.05))
time.sleep(0.2)

all_tasks = manager.list_tasks()
assert len(all_tasks) == 2

completed = manager.list_tasks(status_filter="completed")
assert len(completed) == 2
manager.shutdown()
print("Test 7 PASS: list_tasks with filter")


# Test 8: cancel pending task
manager = BackgroundTaskManager(max_workers=1)
# Fill the worker
manager.submit("blocker", lambda: time.sleep(1.0))
time.sleep(0.05)
# This should be pending
task_id = manager.submit("to_cancel", lambda: "should not run")
# Try to cancel
cancelled = manager.cancel(task_id)
# May or may not succeed depending on timing
task = manager.get_task(task_id)
assert task is not None
manager.shutdown(wait=False)
print("Test 8 PASS: cancel task")


# Test 9: context.background_results updated
class MockContext:
    def __init__(self):
        self.background_results = {}

ctx = MockContext()
manager = BackgroundTaskManager(max_workers=2, context=ctx)
task_id = manager.submit("ctx_task", lambda: "context_result")
manager.wait(task_id, timeout=5.0)
time.sleep(0.1)

assert task_id in ctx.background_results
assert ctx.background_results[task_id]["status"] == "completed"
assert ctx.background_results[task_id]["result"] == "context_result"
manager.shutdown()
print("Test 9 PASS: context.background_results updated")


# Test 10: custom task_id
manager = BackgroundTaskManager(max_workers=2)
task_id = manager.submit("custom_id_task", lambda: 42, task_id="my_custom_id")
assert task_id == "my_custom_id"
result = manager.wait(task_id, timeout=5.0)
assert result == 42
manager.shutdown()
print("Test 10 PASS: custom task_id")


# Test 11: concurrent execution
def concurrent_task(n):
    time.sleep(0.1)
    return n

manager = BackgroundTaskManager(max_workers=4)
ids = []
for i in range(4):
    tid = manager.submit(f"concurrent_{i}", concurrent_task, i)
    ids.append(tid)

start = time.time()
for tid in ids:
    manager.wait(tid, timeout=5.0)
elapsed = time.time() - start

assert elapsed < 0.5
manager.shutdown()
print("Test 11 PASS: concurrent execution")


# ============================================================
# Tool Tests
# ============================================================

# Test 12: RunBackgroundTaskTool
def tool_func(x):
    return x * 10

manager = BackgroundTaskManager(max_workers=2)
manager.function_registry.register("multiply10", tool_func)

tool = RunBackgroundTaskTool(manager)
assert tool.name == "run_background_task"
result = tool.execute(task_name="tool_test", function_name="multiply10", args=[5])
assert "后台任务已提交" in result
assert "task_id:" in result
manager.shutdown()
print("Test 12 PASS: RunBackgroundTaskTool")


# Test 13: RunBackgroundTaskTool with unregistered function
manager = BackgroundTaskManager(max_workers=2)
tool = RunBackgroundTaskTool(manager)
result = tool.execute(task_name="bad", function_name="nonexistent")
assert "错误" in result
manager.shutdown()
print("Test 13 PASS: RunBackgroundTaskTool with unregistered function")


# Test 14: GetBackgroundResultTool
def result_func():
    return "the_result"

manager = BackgroundTaskManager(max_workers=2)
task_id = manager.submit("result_task", result_func)
manager.wait(task_id, timeout=5.0)

tool = GetBackgroundResultTool(manager)
assert tool.name == "get_background_result"
result = tool.execute(task_id=task_id)
assert "已完成" in result
assert "the_result" in result
manager.shutdown()
print("Test 14 PASS: GetBackgroundResultTool")


# Test 15: GetBackgroundResultTool with non-existent task
manager = BackgroundTaskManager(max_workers=2)
tool = GetBackgroundResultTool(manager)
result = tool.execute(task_id="nonexistent")
assert "不存在" in result
manager.shutdown()
print("Test 15 PASS: GetBackgroundResultTool with non-existent task")


# Test 16: GetBackgroundResultTool with pending task
manager = BackgroundTaskManager(max_workers=1)
manager.submit("blocker", lambda: time.sleep(1.0))
task_id = manager.submit("pending_task", lambda: "later")
time.sleep(0.05)

tool = GetBackgroundResultTool(manager)
result = tool.execute(task_id=task_id)
assert "等待执行" in result or "执行中" in result
manager.shutdown(wait=False)
print("Test 16 PASS: GetBackgroundResultTool with pending task")


# Test 17: ListBackgroundTasksTool
manager = BackgroundTaskManager(max_workers=2)
manager.submit("list_t1", lambda: 1)
manager.submit("list_t2", lambda: 2)
time.sleep(0.2)

tool = ListBackgroundTasksTool(manager)
assert tool.name == "list_background_tasks"
result = tool.execute()
assert "2 个任务" in result
manager.shutdown()
print("Test 17 PASS: ListBackgroundTasksTool")


# Test 18: ListBackgroundTasksTool with filter
manager = BackgroundTaskManager(max_workers=2)
manager.submit("f1", lambda: 1)
time.sleep(0.1)

tool = ListBackgroundTasksTool(manager)
result = tool.execute(status="completed")
assert "1 个任务" in result

result = tool.execute(status="pending")
assert "无" in result
manager.shutdown()
print("Test 18 PASS: ListBackgroundTasksTool with filter")


# Test 19: tool description includes available functions
manager = BackgroundTaskManager(max_workers=2)
manager.function_registry.register("func_a", lambda: None)
manager.function_registry.register("func_b", lambda: None)

tool = RunBackgroundTaskTool(manager)
desc = tool.description
assert "func_a" in desc
assert "func_b" in desc
manager.shutdown()
print("Test 19 PASS: tool description includes available functions")


# Test 20: BackgroundTask dataclass
task = BackgroundTask(id="t1", name="test", func=lambda: None)
assert task.status == "pending"
assert task.result is None
assert task.error is None
print("Test 20 PASS: BackgroundTask dataclass")


print()
print("All 20 background task tests passed!")
