import logging
import time
from queue import Queue
from unittest.mock import MagicMock, patch

logging.disable(logging.CRITICAL)

from langchain_core.messages import AIMessage, HumanMessage

from tradingcc.scheduler.cron import CronJob, CronScheduler, DEBOUNCE_SECONDS
from tradingcc.scheduler.coordinator import Coordinator, QueueMessage
from tradingcc.scheduler.runner import SchedulerRunner


# ============================================================
# CronScheduler Tests
# ============================================================

# Test 1: register and unregister
q = Queue()
scheduler = CronScheduler(q)
job = CronJob(id="test1", cron="*/5 * * * *", prompt="test prompt")
scheduler.register(job)
assert scheduler.job_count == 1
assert scheduler.get_job("test1") == job
assert scheduler.unregister("test1") is True
assert scheduler.job_count == 0
print("Test 1 PASS: register and unregister")


# Test 2: duplicate id raises ValueError
q = Queue()
scheduler = CronScheduler(q)
scheduler.register(CronJob(id="dup", cron="* * * * *", prompt="test"))
try:
    scheduler.register(CronJob(id="dup", cron="*/2 * * * *", prompt="test2"))
    assert False, "Should raise ValueError"
except ValueError as e:
    assert "已存在" in str(e)
print("Test 2 PASS: duplicate id raises ValueError")


# Test 3: invalid cron expression raises ValueError
q = Queue()
scheduler = CronScheduler(q)
try:
    scheduler.register(CronJob(id="invalid", cron="not a cron", prompt="test"))
    assert False, "Should raise ValueError"
except ValueError as e:
    assert "无效" in str(e)
print("Test 3 PASS: invalid cron raises ValueError")


# Test 4: list_jobs
q = Queue()
scheduler = CronScheduler(q)
scheduler.register(CronJob(id="j1", cron="* * * * *", prompt="p1"))
scheduler.register(CronJob(id="j2", cron="*/5 * * * *", prompt="p2"))
jobs = scheduler.list_jobs()
assert len(jobs) == 2
assert any(j.id == "j1" for j in jobs)
assert any(j.id == "j2" for j in jobs)
print("Test 4 PASS: list_jobs")


# Test 5: 60s debounce
q = Queue()
scheduler = CronScheduler(q)
job = CronJob(id="debounce", cron="* * * * *", prompt="test")
scheduler.register(job)

now = time.time()
scheduler._last_fired["debounce"] = now
assert scheduler._should_fire("debounce", job, now + 30) is False
assert scheduler._should_fire("debounce", job, now + 61) is True
print("Test 5 PASS: 60s debounce")


# Test 6: _fire puts message in queue
q = Queue()
scheduler = CronScheduler(q)
job = CronJob(id="fire_test", cron="* * * * *", prompt="fire prompt")
scheduler.register(job)

now = time.time()
scheduler._fire(job, now)

assert not q.empty()
msg = q.get()
assert msg["source"] == "cron"
assert msg["job_id"] == "fire_test"
assert msg["content"] == "fire prompt"
assert msg["fired_at"] == now
print("Test 6 PASS: _fire puts message in queue")


# Test 7: recurring=False unregisters after fire
q = Queue()
scheduler = CronScheduler(q)
job = CronJob(id="once", cron="* * * * *", prompt="once", recurring=False)
scheduler.register(job)
assert scheduler.job_count == 1

now = time.time()
scheduler._fire(job, now)
assert scheduler.job_count == 0
print("Test 7 PASS: recurring=False unregisters after fire")


# Test 8: start and stop
q = Queue()
scheduler = CronScheduler(q)
scheduler.start()
assert scheduler._running is True
time.sleep(0.1)
scheduler.stop()
assert scheduler._running is False
print("Test 8 PASS: start and stop")


# ============================================================
# Coordinator Tests
# ============================================================

# Test 9: QueueMessage from_dict
msg = QueueMessage.from_dict({
    "source": "cron",
    "content": "test content",
    "job_id": "job123",
    "fired_at": 1234567890,
})
assert msg.source == "cron"
assert msg.content == "test content"
assert msg.job_id == "job123"
assert msg.metadata["fired_at"] == 1234567890
print("Test 9 PASS: QueueMessage from_dict")


# Test 10: Coordinator processes queue message
q = Queue()
mock_llm = MagicMock()
mock_llm.bind_tools.return_value = mock_llm
mock_llm.invoke.return_value = AIMessage(content="final response")

mock_registry = MagicMock()
mock_registry.list_schemas.return_value = []

coordinator = Coordinator(q, mock_llm, mock_registry)
coordinator.start()

q.put(QueueMessage(source="test", content="test prompt"))
time.sleep(0.5)

coordinator.stop()
assert coordinator.processed_count == 1
assert mock_llm.invoke.called
print("Test 10 PASS: Coordinator processes queue message")


# Test 11: Coordinator handles dict message
q = Queue()
mock_llm = MagicMock()
mock_llm.bind_tools.return_value = mock_llm
mock_llm.invoke.return_value = AIMessage(content="response")

mock_registry = MagicMock()
mock_registry.list_schemas.return_value = []

coordinator = Coordinator(q, mock_llm, mock_registry)
coordinator.start()

q.put({"source": "dict", "content": "dict prompt", "job_id": "d1"})
time.sleep(0.5)

coordinator.stop()
assert coordinator.processed_count == 1
print("Test 11 PASS: Coordinator handles dict message")


# Test 12: result_callback is called
q = Queue()
mock_llm = MagicMock()
mock_llm.bind_tools.return_value = mock_llm
mock_llm.invoke.return_value = AIMessage(content="response")

mock_registry = MagicMock()
mock_registry.list_schemas.return_value = []

callback_results = []
def callback(msg, result):
    callback_results.append((msg, result))

coordinator = Coordinator(q, mock_llm, mock_registry, result_callback=callback)
coordinator.start()

q.put(QueueMessage(source="cb_test", content="cb prompt"))
time.sleep(0.5)

coordinator.stop()
assert len(callback_results) == 1
assert callback_results[0][0].source == "cb_test"
print("Test 12 PASS: result_callback is called")


# ============================================================
# SchedulerRunner Integration Tests
# ============================================================

# Test 13: SchedulerRunner submit
mock_llm = MagicMock()
mock_llm.bind_tools.return_value = mock_llm
mock_llm.invoke.return_value = AIMessage(content="response")

mock_registry = MagicMock()
mock_registry.list_schemas.return_value = []

runner = SchedulerRunner(mock_llm, mock_registry)
runner.start()

runner.submit("user prompt", source="user")
time.sleep(0.5)

runner.stop()
assert runner.coordinator.processed_count == 1
print("Test 13 PASS: SchedulerRunner submit")


# Test 14: SchedulerRunner register cron job
mock_llm = MagicMock()
mock_llm.bind_tools.return_value = mock_llm
mock_llm.invoke.return_value = AIMessage(content="response")

mock_registry = MagicMock()
mock_registry.list_schemas.return_value = []

runner = SchedulerRunner(mock_llm, mock_registry)
runner.register(CronJob(id="cron1", cron="* * * * *", prompt="cron prompt"))
assert runner.scheduler.job_count == 1
assert runner.unregister("cron1") is True
assert runner.scheduler.job_count == 0
print("Test 14 PASS: SchedulerRunner register/unregister")


# Test 15: Full integration - cron triggers execution
mock_llm = MagicMock()
mock_llm.bind_tools.return_value = mock_llm
mock_llm.invoke.return_value = AIMessage(content="cron response")

mock_registry = MagicMock()
mock_registry.list_schemas.return_value = []

runner = SchedulerRunner(mock_llm, mock_registry)
runner.register(CronJob(id="integration", cron="* * * * *", prompt="integration test"))
runner.start()

# Manually trigger the scheduler
now = time.time()
runner.scheduler._last_fired["integration"] = 0
runner.scheduler._fire(runner.scheduler.get_job("integration"), now)
time.sleep(0.5)

runner.stop()
assert runner.coordinator.processed_count == 1
assert mock_llm.invoke.called
print("Test 15 PASS: Full integration - cron triggers execution")


print()
print("All 15 scheduler tests passed!")
