import logging
logging.disable(logging.CRITICAL)

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from tradingcc.agent_loop.compactor import (
    compact_messages,
    _get_session_memory,
    DEFAULT_TRIGGER_COUNT,
    DEFAULT_KEEP_RECENT,
    COMPACT_SYSTEM_PROMPT_TEMPLATE,
)
from tradingcc.agent_loop.session_memory import SessionMemoryManager
import tempfile
import shutil
import os


def make_messages(n):
    """生成 n 条消息。"""
    msgs = []
    for i in range(n):
        if i % 2 == 0:
            msgs.append(HumanMessage(content=f"用户消息 {i}"))
        else:
            msgs.append(AIMessage(content=f"助手回复 {i}"))
    return msgs


class MockContext:
    def __init__(self, session_memory_manager=None):
        self.session_memory_manager = session_memory_manager
        self.last_compact_at = ""


class MockLLM:
    def __init__(self, response_text="这是 LLM 生成的摘要"):
        self.response_text = response_text
        self.call_count = 0

    def invoke(self, messages):
        self.call_count += 1
        return AIMessage(content=self.response_text)


# Test 1: messages < trigger_count -> no compression
msgs = make_messages(50)
result = compact_messages(msgs, trigger_count=80)
assert len(result) == 50
print("Test 1 PASS: below trigger_count -> no compression")


# Test 2: messages == trigger_count -> no compression
msgs = make_messages(80)
result = compact_messages(msgs, trigger_count=80)
assert len(result) == 80
print("Test 2 PASS: at trigger_count -> no compression")


# Test 3: messages > trigger_count with session_memory -> zero LLM calls
import tempfile
d = tempfile.mkdtemp(prefix="compactor_test_")
try:
    mgr = SessionMemoryManager(company="TEST", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("这是会话摘要")
    ctx = MockContext(session_memory_manager=mgr)

    msgs = make_messages(100)
    mock_llm = MockLLM()
    result = compact_messages(msgs, context=ctx, llm=mock_llm, trigger_count=80)

    assert mock_llm.call_count == 0
    assert len(result) == 6
    assert isinstance(result[0], SystemMessage)
    assert "这是会话摘要" in result[0].content
    print("Test 3 PASS: session_memory -> zero LLM calls")
finally:
    shutil.rmtree(d)


# Test 4: messages > trigger_count without session_memory but with llm -> LLM called
msgs = make_messages(100)
mock_llm = MockLLM(response_text="LLM 生成的摘要内容")
ctx = MockContext(session_memory_manager=None)
result = compact_messages(msgs, context=ctx, llm=mock_llm, trigger_count=80)

assert mock_llm.call_count == 1
assert len(result) == 6
assert isinstance(result[0], SystemMessage)
assert "LLM 生成的摘要内容" in result[0].content
print("Test 4 PASS: no session_memory + llm -> LLM called")


# Test 5: messages > trigger_count without session_memory and without llm -> skip
msgs = make_messages(100)
result = compact_messages(msgs, context=None, llm=None, trigger_count=80)
assert len(result) == 100
print("Test 5 PASS: no session_memory + no llm -> skip compression")


# Test 6: last 5 messages preserved
msgs = make_messages(100)
mgr = SessionMemoryManager(company="TEST", trade_date="2026-07-31", persist_dir=tempfile.mkdtemp())
mgr.update_from_compaction("摘要")
ctx = MockContext(session_memory_manager=mgr)
result = compact_messages(msgs, context=ctx, trigger_count=80, keep_recent=5)

assert len(result) == 6
assert result[1].content == "助手回复 95"
assert result[2].content == "用户消息 96"
assert result[3].content == "助手回复 97"
assert result[4].content == "用户消息 98"
assert result[5].content == "助手回复 99"
shutil.rmtree(mgr._persist_dir)
print("Test 6 PASS: last 5 messages preserved")


# Test 7: context.last_compact_at updated
d = tempfile.mkdtemp()
try:
    mgr = SessionMemoryManager(company="TEST", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("摘要")
    ctx = MockContext(session_memory_manager=mgr)
    msgs = make_messages(100)
    result = compact_messages(msgs, context=ctx, trigger_count=80)
    assert ctx.last_compact_at != ""
    print("Test 7 PASS: context.last_compact_at updated")
finally:
    shutil.rmtree(d)


# Test 8: custom keep_recent
d = tempfile.mkdtemp()
try:
    mgr = SessionMemoryManager(company="TEST", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("摘要")
    ctx = MockContext(session_memory_manager=mgr)
    msgs = make_messages(100)
    result = compact_messages(msgs, context=ctx, trigger_count=80, keep_recent=10)
    assert len(result) == 11
    print("Test 8 PASS: custom keep_recent=10")
finally:
    shutil.rmtree(d)


# Test 9: empty messages
result = compact_messages([], trigger_count=80)
assert result == []
print("Test 9 PASS: empty messages -> empty result")


# Test 10: keep_recent >= len(messages) -> no compression
msgs = make_messages(10)
result = compact_messages(msgs, trigger_count=5, keep_recent=10)
assert len(result) == 10
print("Test 10 PASS: keep_recent >= len(messages) -> no compression")


# Test 11: _get_session_memory with manager
d = tempfile.mkdtemp()
try:
    mgr = SessionMemoryManager(company="TEST", trade_date="2026-07-31", persist_dir=d)
    mgr.update_from_compaction("测试摘要")
    ctx = MockContext(session_memory_manager=mgr)
    result = _get_session_memory(ctx)
    assert result == "测试摘要"
    print("Test 11 PASS: _get_session_memory with manager")
finally:
    shutil.rmtree(d)


# Test 12: _get_session_memory without manager
ctx = MockContext(session_memory_manager=None)
ctx.session_memory = "直接属性"
result = _get_session_memory(ctx)
assert result == "直接属性"
print("Test 12 PASS: _get_session_memory without manager (fallback)")


# Test 13: _get_session_memory with None context
result = _get_session_memory(None)
assert result == ""
print("Test 13 PASS: _get_session_memory with None context")


# Test 14: loop.py integration
import inspect
from tradingcc.agent_loop.loop import agent_loop
src = inspect.getsource(agent_loop)
assert "compact_messages" in src
assert "context" in src
print("Test 14 PASS: agent_loop integrates compact_messages with context")


# Test 15: LLM failure returns original messages
class FailingLLM:
    def invoke(self, messages):
        raise Exception("LLM error")

msgs = make_messages(100)
result = compact_messages(msgs, context=None, llm=FailingLLM(), trigger_count=80)
assert len(result) == 100
print("Test 15 PASS: LLM failure -> skip compression")


print()
print("All 15 compactor tests passed!")
