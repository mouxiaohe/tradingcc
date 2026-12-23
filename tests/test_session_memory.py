import json
import logging
import os
import shutil
import tempfile

logging.disable(logging.CRITICAL)

from tradingcc.agent_loop.session_memory import SessionMemoryManager, Milestone


def make_temp_dir():
    return tempfile.mkdtemp(prefix="session_memory_test_")


def cleanup(d):
    if os.path.exists(d):
        shutil.rmtree(d)


# Test 1: empty session_memory by default
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    assert mgr.get() == ""
    assert mgr.milestones == []
    print("Test 1 PASS: empty session_memory by default")
finally:
    cleanup(d)


# Test 2: update_from_compaction sets summary
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("这是会话摘要内容")
    assert mgr.get() == "这是会话摘要内容"
    assert mgr._updated_at != ""
    print("Test 2 PASS: update_from_compaction sets summary")
finally:
    cleanup(d)


# Test 3: update_from_milestone appends to summary
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_milestone("report_completed", "market")
    summary = mgr.get()
    assert "报告完成" in summary
    assert "market" in summary
    assert len(mgr.milestones) == 1
    assert mgr.milestones[0].event_type == "report_completed"
    print("Test 3 PASS: update_from_milestone appends to summary")
finally:
    cleanup(d)


# Test 4: multiple milestones accumulate
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_milestone("report_completed", "market")
    mgr.update_from_milestone("report_completed", "sentiment")
    mgr.update_from_milestone("debate_finished", "investment")
    assert len(mgr.milestones) == 3
    summary = mgr.get()
    assert "market" in summary
    assert "sentiment" in summary
    assert "辩论结束" in summary
    print("Test 4 PASS: multiple milestones accumulate")
finally:
    cleanup(d)


# Test 5: clear resets everything
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("some summary")
    mgr.update_from_milestone("report_completed", "market")
    mgr.clear()
    assert mgr.get() == ""
    assert mgr.milestones == []
    print("Test 5 PASS: clear resets everything")
finally:
    cleanup(d)


# Test 6: save and load
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("测试摘要")
    mgr.update_from_milestone("report_completed", "market")
    mgr.save()

    mgr2 = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    loaded = mgr2.load()
    assert loaded is True
    assert "测试摘要" in mgr2.get()
    assert len(mgr2.milestones) == 1
    assert mgr2.milestones[0].detail == "market"
    print("Test 6 PASS: save and load works")
finally:
    cleanup(d)


# Test 7: load returns False when file not exists
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="NONE", trade_date="9999-99-99", persist_dir=d)
    loaded = mgr.load()
    assert loaded is False
    print("Test 7 PASS: load returns False when file not exists")
finally:
    cleanup(d)


# Test 8: to_dict exports correctly
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="AAPL", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("摘要内容")
    mgr.update_from_milestone("decision_made", "buy")
    data = mgr.to_dict()
    assert data["company"] == "AAPL"
    assert "摘要内容" in data["summary"]
    assert len(data["milestones"]) == 1
    assert data["milestones"][0]["type"] == "decision_made"
    print("Test 8 PASS: to_dict exports correctly")
finally:
    cleanup(d)


# Test 9: Milestone dataclass
m = Milestone(event_type="report_completed", detail="news", at="2026-07-31T10:00:00")
d = m.to_dict()
assert d["type"] == "report_completed"
assert d["detail"] == "news"
m2 = Milestone.from_dict(d)
assert m2.event_type == "report_completed"
assert m2.detail == "news"
print("Test 9 PASS: Milestone dataclass works")


# Test 10: auto-save on update_from_compaction
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="TSLA", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("自动保存测试")
    path = os.path.join(d, "TSLA_2026-07-31.json")
    assert os.path.exists(path)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert "自动保存测试" in data["summary"]
    print("Test 10 PASS: auto-save on update_from_compaction")
finally:
    cleanup(d)


# Test 11: auto-save on update_from_milestone
d = make_temp_dir()
try:
    mgr = SessionMemoryManager(company="GOOG", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_milestone("report_completed", "fundamentals")
    path = os.path.join(d, "GOOG_2026-07-31.json")
    assert os.path.exists(path)
    print("Test 11 PASS: auto-save on update_from_milestone")
finally:
    cleanup(d)


print()
print("All 11 session_memory tests passed!")
