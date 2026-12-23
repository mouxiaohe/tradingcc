import json
import logging
import os
import tempfile
import time
from queue import Queue

logging.disable(logging.CRITICAL)

from tradingcc.scheduler.cron import CronJob, CronScheduler


def make_temp_path():
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.unlink(path)
    return path


def cleanup(path):
    if os.path.exists(path):
        os.unlink(path)


# ============================================================
# 持久化基础测试
# ============================================================

# Test 1: durable=True 注册后写入磁盘
path = make_temp_path()
try:
    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    job = CronJob(id="durable1", cron="*/5 * * * *", prompt="test", durable=True)
    scheduler.register(job)

    assert os.path.exists(path)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 1
    assert data[0]["id"] == "durable1"
    assert data[0]["durable"] is True
    print("Test 1 PASS: durable=True 注册后写入磁盘")
finally:
    cleanup(path)


# Test 2: durable=False 不写入磁盘
path = make_temp_path()
try:
    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    job = CronJob(id="non_durable", cron="* * * * *", prompt="test", durable=False)
    scheduler.register(job)

    assert not os.path.exists(path)
    print("Test 2 PASS: durable=False 不写入磁盘")
finally:
    cleanup(path)


# Test 3: 多个 durable 任务同时持久化
path = make_temp_path()
try:
    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    scheduler.register(CronJob(id="d1", cron="* * * * *", prompt="p1", durable=True))
    scheduler.register(CronJob(id="d2", cron="*/5 * * * *", prompt="p2", durable=True))
    scheduler.register(CronJob(id="d3", cron="*/10 * * * *", prompt="p3", durable=False))

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 2
    ids = {item["id"] for item in data}
    assert ids == {"d1", "d2"}
    print("Test 3 PASS: 多个 durable 任务同时持久化")
finally:
    cleanup(path)


# ============================================================
# 恢复测试
# ============================================================

# Test 4: 重启后从磁盘恢复任务
path = make_temp_path()
try:
    q = Queue()
    scheduler1 = CronScheduler(q, persist_path=path)
    scheduler1.register(CronJob(id="persist1", cron="*/3 * * * *", prompt="persist prompt", durable=True))
    scheduler1.register(CronJob(id="persist2", cron="*/7 * * * *", prompt="persist2 prompt", durable=True))

    # 模拟重启：创建新的 scheduler 实例
    scheduler2 = CronScheduler(q, persist_path=path)
    scheduler2._load_from_disk()

    assert scheduler2.job_count == 2
    assert scheduler2.get_job("persist1") is not None
    assert scheduler2.get_job("persist2") is not None
    assert scheduler2.get_job("persist1").prompt == "persist prompt"
    print("Test 4 PASS: 重启后从磁盘恢复任务")
finally:
    cleanup(path)


# Test 5: start() 自动调用 _load_from_disk
path = make_temp_path()
try:
    q = Queue()
    # 先写入一些任务
    with open(path, "w", encoding="utf-8") as f:
        json.dump([
            {"id": "auto1", "cron": "* * * * *", "prompt": "auto1", "recurring": True, "durable": True},
        ], f)

    scheduler = CronScheduler(q, persist_path=path)
    assert scheduler.job_count == 0
    scheduler.start()
    time.sleep(0.1)
    assert scheduler.job_count == 1
    assert scheduler.get_job("auto1") is not None
    scheduler.stop()
    print("Test 5 PASS: start() 自动调用 _load_from_disk")
finally:
    cleanup(path)


# Test 6: 恢复时跳过无效任务
path = make_temp_path()
try:
    with open(path, "w", encoding="utf-8") as f:
        json.dump([
            {"id": "valid", "cron": "* * * * *", "prompt": "valid", "durable": True},
            {"id": "invalid_no_cron", "prompt": "missing cron", "durable": True},
            {"bad_format": True},
        ], f)

    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    scheduler._load_from_disk()

    assert scheduler.job_count == 1
    assert scheduler.get_job("valid") is not None
    print("Test 6 PASS: 恢复时跳过无效任务")
finally:
    cleanup(path)


# Test 7: 无效 JSON 文件容错
path = make_temp_path()
try:
    with open(path, "w", encoding="utf-8") as f:
        f.write("not valid json {{{")

    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    scheduler._load_from_disk()

    assert scheduler.job_count == 0
    print("Test 7 PASS: 无效 JSON 文件容错")
finally:
    cleanup(path)


# ============================================================
# 删除测试
# ============================================================

# Test 8: unregister 后从磁盘删除
path = make_temp_path()
try:
    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    scheduler.register(CronJob(id="del1", cron="* * * * *", prompt="p1", durable=True))
    scheduler.register(CronJob(id="del2", cron="*/5 * * * *", prompt="p2", durable=True))

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 2

    scheduler.unregister("del1")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 1
    assert data[0]["id"] == "del2"
    print("Test 8 PASS: unregister 后从磁盘删除")
finally:
    cleanup(path)


# Test 9: recurring=False 执行后从磁盘删除
path = make_temp_path()
try:
    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)
    job = CronJob(id="once", cron="* * * * *", prompt="once", recurring=False, durable=True)
    scheduler.register(job)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 1

    now = time.time()
    scheduler._fire(job, now)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 0
    assert scheduler.job_count == 0
    print("Test 9 PASS: recurring=False 执行后从磁盘删除")
finally:
    cleanup(path)


# Test 10: _remove_from_disk 文件不存在时不报错
q = Queue()
scheduler = CronScheduler(q, persist_path="/nonexistent/path.json")
scheduler._remove_from_disk("some_id")
print("Test 10 PASS: _remove_from_disk 文件不存在时不报错")


# ============================================================
# CronJob 序列化测试
# ============================================================

# Test 11: CronJob to_dict / from_dict
job = CronJob(id="test", cron="*/10 * * * *", prompt="test prompt", recurring=False, durable=True)
d = job.to_dict()
assert d["id"] == "test"
assert d["cron"] == "*/10 * * * *"
assert d["prompt"] == "test prompt"
assert d["recurring"] is False
assert d["durable"] is True

job2 = CronJob.from_dict(d)
assert job2.id == job.id
assert job2.cron == job.cron
assert job2.prompt == job.prompt
assert job2.recurring == job.recurring
assert job2.durable == job.durable
print("Test 11 PASS: CronJob to_dict / from_dict")


# ============================================================
# 集成测试：完整生命周期
# ============================================================

# Test 12: 注册 → 持久化 → 模拟重启 → 恢复 → 触发 → 删除
path = make_temp_path()
try:
    q = Queue()

    # 阶段1: 注册持久化任务
    scheduler1 = CronScheduler(q, persist_path=path)
    scheduler1.register(CronJob(id="lifecycle", cron="* * * * *", prompt="lifecycle test", durable=True))
    assert os.path.exists(path)

    # 阶段2: 模拟重启
    scheduler2 = CronScheduler(q, persist_path=path)
    scheduler2._load_from_disk()
    assert scheduler2.job_count == 1

    # 阶段3: 触发任务
    job = scheduler2.get_job("lifecycle")
    now = time.time()
    scheduler2._fire(job, now)
    assert not q.empty()
    msg = q.get()
    assert msg["job_id"] == "lifecycle"

    # 阶段4: 注销并验证磁盘删除
    scheduler2.unregister("lifecycle")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 0

    print("Test 12 PASS: 完整生命周期")
finally:
    cleanup(path)


# Test 13: 混合 durables 和非 durables 的生命周期
path = make_temp_path()
try:
    q = Queue()
    scheduler = CronScheduler(q, persist_path=path)

    scheduler.register(CronJob(id="d1", cron="* * * * *", prompt="d1", durable=True))
    scheduler.register(CronJob(id="nd1", cron="* * * * *", prompt="nd1", durable=False))
    scheduler.register(CronJob(id="d2", cron="*/5 * * * *", prompt="d2", durable=True))

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 2

    scheduler.unregister("d1")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 1
    assert data[0]["id"] == "d2"

    assert scheduler.job_count == 2

    print("Test 13 PASS: 混合 durables 和非 durables")
finally:
    cleanup(path)


print()
print("All 13 durable jobs tests passed!")
