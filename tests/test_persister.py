import json
import logging
import os
import shutil
import tempfile

logging.disable(logging.CRITICAL)

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from tradingcc.agent_loop.persister import (
    persist_large_results,
    _find_tool_name,
    _format_size,
    DEFAULT_THRESHOLD,
    PLACEHOLDER_TEMPLATE,
)


def make_tool_pair(tool_name, content, tool_use_id="tc_1"):
    ai = AIMessage(content="", tool_calls=[{"name": tool_name, "args": {}, "id": tool_use_id}])
    tm = ToolMessage(content=content, tool_call_id=tool_use_id)
    return [ai, tm]


def make_temp_dir():
    d = tempfile.mkdtemp(prefix="persister_test_")
    return d


def cleanup(d):
    if os.path.exists(d):
        shutil.rmtree(d)


# Test 1: no ToolMessage -> no change
d = make_temp_dir()
try:
    msgs = [HumanMessage(content="hi"), AIMessage(content="hello")]
    result = persist_large_results(msgs, output_dir=d)
    assert len(result) == 2
    assert result[0].content == "hi"
    assert result[1].content == "hello"
    print("Test 1 PASS: no ToolMessage -> no change")
finally:
    cleanup(d)


# Test 2: small content below threshold -> not persisted
d = make_temp_dir()
try:
    msgs = [
        *make_tool_pair("tool_a", "small result", "tc_1"),
    ]
    result = persist_large_results(msgs, threshold=1000, output_dir=d)
    assert len(result) == 2
    assert result[1].content == "small result"
    assert not os.listdir(d)
    print("Test 2 PASS: below threshold -> not persisted")
finally:
    cleanup(d)


# Test 3: content above threshold -> persisted
d = make_temp_dir()
try:
    big_content = "x" * 500
    msgs = [
        *make_tool_pair("get_market_data", big_content, "tc_big"),
    ]
    result = persist_large_results(msgs, threshold=100, output_dir=d)
    assert len(result) == 2
    assert "persisted-output" in result[1].content
    assert "get_market_data" in result[1].content
    assert "tc_big.json" in result[1].content

    file_path = os.path.join(d, "tc_big.json")
    assert os.path.exists(file_path)
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["tool_call_id"] == "tc_big"
    assert data["tool_name"] == "get_market_data"
    assert data["content"] == big_content
    assert data["original_size"] == 500
    assert "persisted_at" in data
    print("Test 3 PASS: above threshold -> persisted with metadata")
finally:
    cleanup(d)


# Test 4: preview is first 200 chars
d = make_temp_dir()
try:
    big_content = "A" * 200 + "B" * 300
    msgs = [*make_tool_pair("tool_x", big_content, "tc_pv")]
    result = persist_large_results(msgs, threshold=100, output_dir=d)
    placeholder = result[1].content
    assert 'preview="' in placeholder
    assert "B" not in placeholder.split('preview="')[1].rstrip('"/>')
    print("Test 4 PASS: preview is first 200 chars")
finally:
    cleanup(d)


# Test 5: tool_call_id preserved
d = make_temp_dir()
try:
    big_content = "y" * 500
    msgs = [*make_tool_pair("tool_y", big_content, "tc_id_check")]
    result = persist_large_results(msgs, threshold=100, output_dir=d)
    assert result[1].tool_call_id == "tc_id_check"
    print("Test 5 PASS: tool_call_id preserved")
finally:
    cleanup(d)


# Test 6: original list not modified
d = make_temp_dir()
try:
    big_content = "z" * 500
    msgs = [*make_tool_pair("tool_z", big_content, "tc_orig")]
    original_content = msgs[1].content
    result = persist_large_results(msgs, threshold=100, output_dir=d)
    assert msgs[1].content == original_content
    assert "persisted-output" in result[1].content
    print("Test 6 PASS: original list not modified")
finally:
    cleanup(d)


# Test 7: MANIFEST.json created and updated
d = make_temp_dir()
manifest_dir = tempfile.mkdtemp(prefix="manifest_test_")
try:
    import tradingcc.agent_loop.persister as persister_mod
    old_manifest = persister_mod.MANIFEST_FILE
    persister_mod.MANIFEST_FILE = os.path.join(manifest_dir, "MANIFEST.json")

    big_content = "data" * 200
    msgs = [*make_tool_pair("tool_m", big_content, "tc_manifest")]
    result = persist_large_results(msgs, threshold=100, output_dir=d)

    manifest_path = persister_mod.MANIFEST_FILE
    assert os.path.exists(manifest_path)
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    assert len(manifest) == 1
    assert manifest[0]["tool_call_id"] == "tc_manifest"
    assert manifest[0]["tool_name"] == "tool_m"
    assert manifest[0]["original_size"] == 800
    assert "preview" in manifest[0]
    assert "persisted_at" in manifest[0]
    print("Test 7 PASS: MANIFEST.json created with correct metadata")
finally:
    persister_mod.MANIFEST_FILE = old_manifest
    cleanup(d)
    cleanup(manifest_dir)


# Test 8: multiple persists accumulate in MANIFEST
d = make_temp_dir()
manifest_dir = tempfile.mkdtemp(prefix="manifest_test_")
try:
    import tradingcc.agent_loop.persister as persister_mod
    old_manifest = persister_mod.MANIFEST_FILE
    persister_mod.MANIFEST_FILE = os.path.join(manifest_dir, "MANIFEST.json")

    msgs = [
        *make_tool_pair("tool_a", "a" * 500, "tc_1"),
        *make_tool_pair("tool_b", "b" * 500, "tc_2"),
        *make_tool_pair("tool_c", "small", "tc_3"),
    ]
    result = persist_large_results(msgs, threshold=100, output_dir=d)

    manifest_path = persister_mod.MANIFEST_FILE
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    assert len(manifest) == 2
    assert manifest[0]["tool_call_id"] == "tc_1"
    assert manifest[1]["tool_call_id"] == "tc_2"

    tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
    assert "persisted-output" in tool_msgs[0].content
    assert "persisted-output" in tool_msgs[1].content
    assert tool_msgs[2].content == "small"
    print("Test 8 PASS: multiple persists accumulate in MANIFEST")
finally:
    persister_mod.MANIFEST_FILE = old_manifest
    cleanup(d)
    cleanup(manifest_dir)


# Test 9: _find_tool_name
msgs = [
    AIMessage(content="", tool_calls=[{"name": "my_tool", "args": {}, "id": "tc_99"}]),
    ToolMessage(content="result", tool_call_id="tc_99"),
]
name = _find_tool_name(msgs, "tc_99")
assert name == "my_tool"
print("Test 9 PASS: _find_tool_name works")


# Test 10: _find_tool_name returns unknown for missing
name = _find_tool_name([], "tc_missing")
assert name == "unknown"
print("Test 10 PASS: _find_tool_name returns 'unknown' for missing")


# Test 11: _format_size
assert _format_size(500) == "500B"
assert _format_size(1024) == "1.0KB"
assert _format_size(204800) == "200.0KB"
assert _format_size(1048576) == "1.0MB"
print("Test 11 PASS: _format_size works")


# Test 12: placeholder format
d = make_temp_dir()
try:
    big_content = "hello world " * 100
    msgs = [*make_tool_pair("test_tool", big_content, "tc_fmt")]
    result = persist_large_results(msgs, threshold=100, output_dir=d)
    placeholder = result[1].content
    assert placeholder.startswith("<persisted-output")
    assert 'file="' in placeholder
    assert 'tool="test_tool"' in placeholder
    assert 'size="' in placeholder
    assert 'preview="' in placeholder
    assert placeholder.endswith('/>')
    print("Test 12 PASS: placeholder format correct")
finally:
    cleanup(d)


# Test 13: loop.py integration
import inspect
from tradingcc.agent_loop.loop import agent_loop
src = inspect.getsource(agent_loop)
assert "preprocess_for_send" in src
print("Test 13 PASS: agent_loop integrates persist_large_results via preprocess_for_send")


# Test 14: empty messages
d = make_temp_dir()
try:
    result = persist_large_results([], output_dir=d)
    assert result == []
    print("Test 14 PASS: empty messages -> empty result")
finally:
    cleanup(d)


print()
print("All 14 tests passed!")
