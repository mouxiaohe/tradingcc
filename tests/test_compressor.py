import logging
logging.disable(logging.CRITICAL)

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from tradingcc.agent_loop.compressor import compress_tools, _find_tool_name, PLACEHOLDER_TEMPLATE


def make_tool_pair(tool_name, content, tool_use_id="tc_1"):
    ai = AIMessage(content="", tool_calls=[{"name": tool_name, "args": {}, "id": tool_use_id}])
    tm = ToolMessage(content=content, tool_call_id=tool_use_id)
    return [ai, tm]


# Test 1: no ToolMessage -> no change
msgs = [HumanMessage(content="hi"), AIMessage(content="hello")]
result = compress_tools(msgs)
assert len(result) == 2
assert result[0].content == "hi"
assert result[1].content == "hello"
print("Test 1 PASS: no ToolMessage -> no change")

# Test 2: fewer than keep_recent ToolMessages -> all preserved
msgs = [
    HumanMessage(content="start"),
    *make_tool_pair("tool_a", "result_a_long_content", "tc_1"),
    *make_tool_pair("tool_b", "result_b_long_content", "tc_2"),
]
result = compress_tools(msgs, keep_recent=3)
assert len(result) == len(msgs)
tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
assert len(tool_msgs) == 2
assert tool_msgs[0].content == "result_a_long_content"
assert tool_msgs[1].content == "result_b_long_content"
print("Test 2 PASS: fewer than keep_recent -> all preserved")

# Test 3: exactly keep_recent -> all preserved
msgs = [
    HumanMessage(content="start"),
    *make_tool_pair("tool_a", "result_a", "tc_1"),
    *make_tool_pair("tool_b", "result_b", "tc_2"),
    *make_tool_pair("tool_c", "result_c", "tc_3"),
]
result = compress_tools(msgs, keep_recent=3)
tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
assert all("old-tool-result" not in m.content for m in tool_msgs)
print("Test 3 PASS: exactly keep_recent -> all preserved")

# Test 4: more than keep_recent -> older ones compressed
msgs = [
    HumanMessage(content="start"),
    *make_tool_pair("tool_a", "result_a_long", "tc_1"),
    *make_tool_pair("tool_b", "result_b_long", "tc_2"),
    *make_tool_pair("tool_c", "result_c_long", "tc_3"),
    *make_tool_pair("tool_d", "result_d_long", "tc_4"),
    *make_tool_pair("tool_e", "result_e_long", "tc_5"),
]
result = compress_tools(msgs, keep_recent=3)
tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
assert len(tool_msgs) == 5

# First 2 should be compressed
assert "old-tool-result" in tool_msgs[0].content
assert "old-tool-result" in tool_msgs[1].content
assert 'tool_name="tool_a"' in tool_msgs[0].content
assert 'tool_name="tool_b"' in tool_msgs[1].content

# Last 3 should be full
assert tool_msgs[2].content == "result_c_long"
assert tool_msgs[3].content == "result_d_long"
assert tool_msgs[4].content == "result_e_long"
print("Test 4 PASS: older compressed, recent 3 preserved")

# Test 5: tool_call_id preserved after compression
msgs = [
    *make_tool_pair("tool_x", "old_result", "tc_100"),
    *make_tool_pair("tool_y", "new_result", "tc_200"),
    *make_tool_pair("tool_z", "newest", "tc_300"),
    *make_tool_pair("tool_w", "latest", "tc_400"),
]
result = compress_tools(msgs, keep_recent=3)
tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
assert tool_msgs[0].tool_call_id == "tc_100"
assert tool_msgs[1].tool_call_id == "tc_200"
assert tool_msgs[2].tool_call_id == "tc_300"
assert tool_msgs[3].tool_call_id == "tc_400"
print("Test 5 PASS: tool_call_id preserved")

# Test 6: tool_name correctly extracted
msgs = [
    *make_tool_pair("get_stock_data", "old_data", "tc_1"),
    *make_tool_pair("analyze", "recent", "tc_2"),
    *make_tool_pair("calculate", "newest", "tc_3"),
    *make_tool_pair("format", "latest", "tc_4"),
]
result = compress_tools(msgs, keep_recent=3)
compressed = [m for m in result if isinstance(m, ToolMessage) and "old-tool-result" in m.content]
assert len(compressed) == 1
assert 'tool_name="get_stock_data"' in compressed[0].content
print("Test 6 PASS: tool_name correctly in placeholder")

# Test 7: does not modify original list
original_content = "original_long_content"
msgs = [
    *make_tool_pair("tool_a", original_content, "tc_1"),
    *make_tool_pair("tool_b", "recent", "tc_2"),
    *make_tool_pair("tool_c", "newest", "tc_3"),
    *make_tool_pair("tool_d", "latest", "tc_4"),
]
result = compress_tools(msgs, keep_recent=3)
assert msgs[1].content == original_content
assert "old-tool-result" in result[1].content
print("Test 7 PASS: original list not modified")

# Test 8: empty messages
result = compress_tools([], keep_recent=3)
assert result == []
print("Test 8 PASS: empty messages -> empty result")

# Test 9: custom keep_recent
msgs = [
    *make_tool_pair("t1", "r1", "tc_1"),
    *make_tool_pair("t2", "r2", "tc_2"),
    *make_tool_pair("t3", "r3", "tc_3"),
    *make_tool_pair("t4", "r4", "tc_4"),
    *make_tool_pair("t5", "r5", "tc_5"),
]
result = compress_tools(msgs, keep_recent=1)
tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
compressed = [m for m in tool_msgs if "old-tool-result" in m.content]
full = [m for m in tool_msgs if "old-tool-result" not in m.content]
assert len(compressed) == 4
assert len(full) == 1
assert full[0].content == "r5"
print("Test 9 PASS: custom keep_recent=1 works")

# Test 10: _find_tool_name
msgs = [
    AIMessage(content="", tool_calls=[{"name": "my_tool", "args": {}, "id": "tc_99"}]),
    ToolMessage(content="result", tool_call_id="tc_99"),
]
name = _find_tool_name(msgs, "tc_99")
assert name == "my_tool"
print("Test 10 PASS: _find_tool_name works")

# Test 11: _find_tool_name returns unknown for missing
name = _find_tool_name([], "tc_missing")
assert name == "unknown"
print("Test 11 PASS: _find_tool_name returns 'unknown' for missing")

# Test 12: loop.py integration
import inspect
from tradingcc.agent_loop.loop import agent_loop
src = inspect.getsource(agent_loop)
assert "preprocess_for_send" in src
print("Test 12 PASS: agent_loop integrates compress_tools via preprocess_for_send")

# Test 13: placeholder format check
msgs = [
    *make_tool_pair("test_tool", "old_content", "tc_1"),
    *make_tool_pair("t2", "r2", "tc_2"),
    *make_tool_pair("t3", "r3", "tc_3"),
    *make_tool_pair("t4", "r4", "tc_4"),
]
result = compress_tools(msgs, keep_recent=3)
compressed = [m for m in result if isinstance(m, ToolMessage) and "old-tool-result" in m.content][0]
expected = PLACEHOLDER_TEMPLATE.format(tool_name="test_tool")
assert compressed.content == expected
print("Test 13 PASS: placeholder format matches template")

print()
print("All 13 tests passed!")
