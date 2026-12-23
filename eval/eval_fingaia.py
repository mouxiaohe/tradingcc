"""
FinGAIA 评测框架 - TradingCC 适配版

用法:
    python eval_fingaia.py                          # 评测全部36题
    python eval_fingaia.py --ids 9,16,17            # 只评测指定题目
    python eval_fingaia.py --difficulty 1            # 只评测难度1
    python eval_fingaia.py --industry 证券           # 只评测证券行业
    python eval_fingaia.py --limit 5                 # 只评测前5题
    python eval_fingaia.py --dry-run                 # 不实际调用LLM，只验证流程
"""

import os
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
import json
import re
import time
import argparse
import logging
from typing import Any, List, Optional, Dict
from dataclasses import dataclass, field, asdict
from datetime import datetime

_EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
_TRADINGCC_PKG_DIR = os.path.dirname(_EVAL_DIR)
_PROJECT_ROOT = os.path.dirname(_TRADINGCC_PKG_DIR)
for _p in (_TRADINGCC_PKG_DIR, _PROJECT_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from langchain_core.messages import (
    AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage,
)

from tradingcc.config import create_llm, get_config
from tradingcc.agent_loop import (
    AgentLoopConfig, TradingContext, ToolRegistry, build_system_prompt,
)
from tradingcc.agent_loop.loop import preprocess_for_send
from tradingcc.agent_loop.compactor import compact_messages, exceeds_context_window
from tradingcc.memory import MemoryStore
from tradingcc.agent_loop.session_memory import SessionMemoryManager
from tradingcc.tools import (
    register_all_tools, register_todo_tool, register_task_system_tools,
    register_task_tool, register_investment_debate_tool, register_risk_debate_tool,
)
from tradingcc.sub_agents import SubAgentRegistry, register_all_sub_agents
from tradingcc.task_system import reset_interrupted_tasks
from tradingcc.hooks import HookRegistry

logger = logging.getLogger(__name__)

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
TEST_DATA_PATH = os.path.join(EVAL_DIR, "fingaia_tradingcc_36.json")
RESULTS_DIR = os.path.join(EVAL_DIR, "results")

EVAL_SYSTEM_PROMPT = (
    "你是一个金融知识问答助手。请根据用户的问题，给出准确、简洁的回答。"
    "你可以使用各种工具来获取数据、执行计算。"
    "回答要求：尽量给出简洁明确的答案，不要冗长的分析过程。"
    "如果是数值题，直接给出数值；如果是名称题，直接给出名称。"
)

DATA_SOURCE_ENV_MAP = {
    "tushare_token": "TUSHARE_TOKEN",
    "alpha_vantage_key": "ALPHA_VANTAGE_API_KEY",
    "finnhub_api_key": "FINNHUB_API_KEY",
    "google_api_key": "GOOGLE_API_KEY",
    "dashscope_api_key": "DASHSCOPE_API_KEY",
    "deepseek_api_key": "DEEPSEEK_API_KEY",
}


@dataclass
class QuestionResult:
    id: int
    industry: str
    difficulty: int
    capability: str
    question: str
    ground_truth: str
    prediction: str
    exact_match: bool
    contains_match: bool
    numeric_match: Optional[bool]
    llm_judge: Optional[bool]
    llm_judge_reason: Optional[str]
    tool_calls_count: int
    elapsed_seconds: float
    error: Optional[str] = None


@dataclass
class EvalReport:
    timestamp: str
    model: str
    total: int
    answered: int
    errors: int
    exact_match_rate: float
    contains_match_rate: float
    numeric_match_rate: Optional[float]
    llm_judge_rate: Optional[float]
    avg_tool_calls: float
    avg_elapsed_seconds: float
    per_industry: Dict
    per_difficulty: Dict
    per_capability: Dict
    results: List[QuestionResult]


# ─── 答案匹配 ────────────────────────────────────────────────────────

def normalize(text: str) -> str:
    """标准化答案文本：去空格、标点、统一大小写。"""
    t = text.strip().lower()
    t = re.sub(r'[\s\u3000]+', '', t)
    t = re.sub(r'[，。；：、！？,.:;!?""''（）\(\)\[\]【】{}"\'`]', '', t)
    return t


def extract_number(text: str) -> Optional[str]:
    """从文本中提取关键数值。"""
    nums = re.findall(r'-?\d+\.?\d*', text.replace(',', '').replace('，', ''))
    return nums[-1] if nums else None


def check_exact_match(prediction: str, ground_truth: str) -> bool:
    """精确匹配：标准化后完全相等。"""
    return normalize(prediction) == normalize(ground_truth)


def check_contains_match(prediction: str, ground_truth: str) -> bool:
    """包含匹配：预测答案中包含标准答案。"""
    p = normalize(prediction)
    g = normalize(ground_truth)
    if not g:
        return False
    if g in p:
        return True
    gt_num = extract_number(ground_truth)
    pred_num = extract_number(prediction)
    if gt_num and pred_num:
        try:
            return abs(float(gt_num) - float(pred_num)) < 1e-6
        except ValueError:
            pass
    gt_parts = re.split(r'[;；,，]', ground_truth)
    if len(gt_parts) > 1:
        return all(normalize(part) in p for part in gt_parts if normalize(part))
    return False


def check_numeric_match(prediction: str, ground_truth: str, tolerance: float = 0.01) -> Optional[bool]:
    """数值匹配：提取数值并比较，允许一定误差。

    Returns:
        True/False 如果双方都能提取出数值，None 如果不包含可比较数值。
    """
    gt_nums = re.findall(r'-?\d+\.?\d*', ground_truth.replace(',', '').replace('，', ''))
    pred_nums = re.findall(r'-?\d+\.?\d*', prediction.replace(',', '').replace('，', ''))
    if not gt_nums:
        return None
    for gt_n in gt_nums:
        gt_val = float(gt_n)
        found = False
        for pred_n in pred_nums:
            pred_val = float(pred_n)
            if gt_val == 0:
                if abs(pred_val) < tolerance:
                    found = True
                    break
            elif abs(pred_val - gt_val) / max(abs(gt_val), 1e-10) <= tolerance:
                found = True
                break
        if not found:
            return False
    return True


def check_llm_judge(
    question: str,
    prediction: str,
    ground_truth: str,
    llm: Any,
) -> tuple:
    """LLM裁判：判断预测答案是否正确回答了问题。

    Returns:
        (is_correct: bool, reason: str)
    """
    judge_prompt = f"""你是一个评测裁判。请判断给定的回答是否正确回答了问题。

问题: {question}

标准答案: {ground_truth}

待评测回答: {prediction[:2000]}

请判断待评测回答是否包含了标准答案的核心内容。注意：
1. 回答可能比标准答案更长，只要包含正确答案即可
2. 数值答案允许微小误差（如四舍五入差异）
3. 如果回答明确给出了与标准答案一致的内容，判为正确
4. 如果回答没有给出明确答案，或答案与标准答案矛盾，判为错误

请只回答一个JSON: {{"correct": true/false, "reason": "简短理由"}}"""

    try:
        from langchain_core.messages import HumanMessage as HM
        response = llm.invoke([HM(content=judge_prompt)])
        content = response.content if hasattr(response, 'content') else str(response)
        match = re.search(r'\{[^}]*"correct"\s*:\s*(true|false)[^}]*\}', content, re.IGNORECASE)
        if match:
            is_correct = match.group(1).lower() == "true"
            reason_match = re.search(r'"reason"\s*:\s*"([^"]*)"', content)
            reason = reason_match.group(1) if reason_match else ""
            return is_correct, reason
        if "true" in content.lower()[:50]:
            return True, "LLM判断正确"
        return False, "LLM判断错误"
    except Exception as e:
        return False, f"LLM裁判调用失败: {e}"


# ─── TradingCC 初始化 ────────────────────────────────────────────────

def init_tradingcc():
    """初始化 TradingCC 系统，返回所有必要组件。"""
    cfg = get_config()

    for yaml_key, env_name in DATA_SOURCE_ENV_MAP.items():
        yaml_value = (getattr(cfg, "data_sources", {}) or {}).get(yaml_key, "")
        if yaml_value:
            current = os.environ.get(env_name, "")
            if not current or current.startswith(("your_", "xxx", "sk-xxx")):
                os.environ[env_name] = str(yaml_value)

    llm = create_llm(cfg.llm)
    model_name = f"{cfg.llm.provider}/{cfg.llm.model}"

    registry = ToolRegistry()
    register_all_tools(registry)
    register_todo_tool(registry)
    task_store = register_task_system_tools(registry)
    reset_interrupted_tasks(task_store)

    memory_store = MemoryStore(base_dir=".")
    session_mgr = SessionMemoryManager(company="", trade_date="", persist_dir=".session")

    context = TradingContext(
        company="",
        trade_date="",
        memory_store=memory_store,
        session_memory_manager=session_mgr,
        task_store=task_store,
    )

    sub_agent_registry = SubAgentRegistry()
    register_all_sub_agents(sub_agent_registry, llm=llm, context=context)
    register_task_tool(registry, sub_agent_registry, context=context)
    register_investment_debate_tool(registry, debate_llm=llm, context=context)
    register_risk_debate_tool(registry, llm=llm, context=context)

    loop_cfg = AgentLoopConfig(
        max_iterations=cfg.agent_loop.max_iterations,
        max_tokens=cfg.agent_loop.max_tokens,
        temperature=cfg.agent_loop.temperature,
        context_window=cfg.agent_loop.context_window,
    )

    tool_schemas = registry.list_schemas()
    llm_with_tools = llm.bind_tools(tool_schemas) if tool_schemas else llm

    return {
        "llm": llm,
        "llm_with_tools": llm_with_tools,
        "registry": registry,
        "config": loop_cfg,
        "context": context,
        "model_name": model_name,
    }


# ─── 单题执行 ────────────────────────────────────────────────────────

def run_single_question(
    question: str,
    components: dict,
    dry_run: bool = False,
) -> dict:
    """执行单个问题，返回预测答案和执行统计。"""
    llm = components["llm"]
    llm_with_tools = components["llm_with_tools"]
    registry = components["registry"]
    config = components["config"]
    context = components["context"]

    conversation: List[BaseMessage] = []
    conversation.append(HumanMessage(content=question))

    full_messages: List[BaseMessage] = [
        SystemMessage(content=EVAL_SYSTEM_PROMPT)
    ] + conversation

    total_tool_calls = 0
    final_response = ""

    if dry_run:
        return {
            "prediction": "[DRY RUN]",
            "tool_calls_count": 0,
            "elapsed_seconds": 0.0,
            "error": None,
        }

    start = time.time()
    try:
        for iteration in range(config.max_iterations):
            send_messages = preprocess_for_send(full_messages)

            if exceeds_context_window(send_messages, config.context_window):
                compacted = compact_messages(full_messages, context=context, llm=llm, force=True)
                if len(compacted) < len(full_messages):
                    full_messages = compacted
                    send_messages = preprocess_for_send(full_messages)

            response: AIMessage = llm_with_tools.invoke(send_messages)
            full_messages.append(response)
            conversation.append(response)

            tool_calls = getattr(response, "tool_calls", None) or []

            if not tool_calls:
                final_response = response.content or ""
                break

            for tc in tool_calls:
                total_tool_calls += 1
                tool_name = tc.get("name", "")
                tool_args = tc.get("args", {})
                tool_use_id = tc.get("id", "")

                logger.info(f"  [tool] {tool_name}({json.dumps(tool_args, ensure_ascii=False)[:100]})")

                result = registry.execute(tool_name, **tool_args)
                content = result.to_content()

                tool_msg = ToolMessage(content=content, tool_call_id=tool_use_id)
                full_messages.append(tool_msg)
                conversation.append(tool_msg)

        else:
            final_response = "(达到最大迭代次数)"

    except Exception as e:
        elapsed = time.time() - start
        return {
            "prediction": "",
            "tool_calls_count": total_tool_calls,
            "elapsed_seconds": elapsed,
            "error": str(e),
        }

    elapsed = time.time() - start
    return {
        "prediction": final_response,
        "tool_calls_count": total_tool_calls,
        "elapsed_seconds": elapsed,
        "error": None,
    }


# ─── 评测主循环 ──────────────────────────────────────────────────────

def run_eval(
    questions: List[dict],
    components: dict,
    dry_run: bool = False,
    use_llm_judge: bool = False,
) -> List[QuestionResult]:
    """对一组问题执行评测，返回结果列表。"""
    results = []
    total = len(questions)
    llm = components.get("llm")

    for idx, q in enumerate(questions):
        qid = q["id"]
        print(f"\n[{idx+1}/{total}] 题目 {qid} ({q['industry']}, 难度{q['difficulty']})")
        print(f"  Q: {q['question'][:100]}...")
        print(f"  标准答案: {q['answer']}")

        exec_result = run_single_question(q["question"], components, dry_run=dry_run)

        prediction = exec_result["prediction"]
        if dry_run:
            em, cm, nm, lj, lj_reason = False, False, None, None, None
        else:
            em = check_exact_match(prediction, q["answer"])
            cm = check_contains_match(prediction, q["answer"])
            nm = check_numeric_match(prediction, q["answer"])
            lj, lj_reason = None, None
            if use_llm_judge and llm and not em:
                lj, lj_reason = check_llm_judge(q["question"], prediction, q["answer"], llm)

        print(f"  预测: {prediction[:150]}...")
        em_str = "OK" if em else "X"
        cm_str = "OK" if cm else "X"
        nm_str = "OK" if nm else ("X" if nm is False else "-")
        lj_str = "OK" if lj else ("X" if lj is False else "-")
        print(f"  EM: {em_str}  CM: {cm_str}  NM: {nm_str}  LLM-J: {lj_str}")
        print(f"  工具调用: {exec_result['tool_calls_count']}次  "
              f"耗时: {exec_result['elapsed_seconds']:.1f}s")

        result = QuestionResult(
            id=qid,
            industry=q["industry"],
            difficulty=q["difficulty"],
            capability=q["capability"],
            question=q["question"],
            ground_truth=q["answer"],
            prediction=prediction,
            exact_match=em,
            contains_match=cm,
            numeric_match=nm,
            llm_judge=lj,
            llm_judge_reason=lj_reason,
            tool_calls_count=exec_result["tool_calls_count"],
            elapsed_seconds=exec_result["elapsed_seconds"],
            error=exec_result.get("error"),
        )
        results.append(result)

    return results


# ─── 指标计算 ────────────────────────────────────────────────────────

def compute_metrics(results: List[QuestionResult], model_name: str) -> EvalReport:
    """计算综合评价指标。"""
    total = len(results)
    answered = sum(1 for r in results if not r.error)
    errors = total - answered

    em_count = sum(1 for r in results if r.exact_match)
    cm_count = sum(1 for r in results if r.contains_match)
    nm_valid = [r for r in results if r.numeric_match is not None]
    nm_count = sum(1 for r in nm_valid if r.numeric_match)
    lj_valid = [r for r in results if r.llm_judge is not None]
    lj_count = sum(1 for r in lj_valid if r.llm_judge)

    avg_tools = sum(r.tool_calls_count for r in results) / total if total else 0
    avg_time = sum(r.elapsed_seconds for r in results) / total if total else 0

    def _subset_stats(subset):
        n = len(subset)
        if n == 0:
            return {"total": 0, "exact_match": 0, "exact_match_rate": 0,
                    "contains_match": 0, "contains_match_rate": 0}
        em = sum(1 for r in subset if r.exact_match)
        cm = sum(1 for r in subset if r.contains_match)
        return {
            "total": n,
            "exact_match": em,
            "exact_match_rate": round(em / n, 4),
            "contains_match": cm,
            "contains_match_rate": round(cm / n, 4),
        }

    per_industry = {}
    for ind in sorted(set(r.industry for r in results)):
        per_industry[ind] = _subset_stats([r for r in results if r.industry == ind])

    per_difficulty = {}
    diff_names = {1: "基础业务分析", 2: "资产决策支持", 3: "战略风险管理"}
    for diff in sorted(set(r.difficulty for r in results)):
        per_difficulty[diff_names.get(diff, str(diff))] = _subset_stats(
            [r for r in results if r.difficulty == diff]
        )

    per_capability = {}
    for cap in sorted(set(r.capability for r in results)):
        per_capability[cap] = _subset_stats([r for r in results if r.capability == cap])

    return EvalReport(
        timestamp=datetime.now().isoformat(),
        model=model_name,
        total=total,
        answered=answered,
        errors=errors,
        exact_match_rate=round(em_count / total, 4) if total else 0,
        contains_match_rate=round(cm_count / total, 4) if total else 0,
        numeric_match_rate=round(nm_count / len(nm_valid), 4) if nm_valid else None,
        llm_judge_rate=round(lj_count / len(lj_valid), 4) if lj_valid else None,
        avg_tool_calls=round(avg_tools, 1),
        avg_elapsed_seconds=round(avg_time, 1),
        per_industry=per_industry,
        per_difficulty=per_difficulty,
        per_capability=per_capability,
        results=results,
    )


# ─── 结果输出 ────────────────────────────────────────────────────────

def print_report(report: EvalReport) -> None:
    """打印评测报告。"""
    print("\n" + "=" * 70)
    print("  FinGAIA 评测报告 - TradingCC")
    print("=" * 70)
    print(f"  时间: {report.timestamp}")
    print(f"  模型: {report.model}")
    print(f"  总题数: {report.total}  成功: {report.answered}  错误: {report.errors}")
    print()

    print("─── 总体指标 ───")
    print(f"  精确匹配率 (EM):       {report.exact_match_rate:.2%}  "
          f"({sum(1 for r in report.results if r.exact_match)}/{report.total})")
    print(f"  包含匹配率 (CM):       {report.contains_match_rate:.2%}  "
          f"({sum(1 for r in report.results if r.contains_match)}/{report.total})")
    if report.numeric_match_rate is not None:
        nm_valid = sum(1 for r in report.results if r.numeric_match is not None)
        nm_ok = sum(1 for r in report.results if r.numeric_match)
        print(f"  数值匹配率 (NM):       {report.numeric_match_rate:.2%}  ({nm_ok}/{nm_valid})")
    if report.llm_judge_rate is not None:
        lj_valid = sum(1 for r in report.results if r.llm_judge is not None)
        lj_ok = sum(1 for r in report.results if r.llm_judge)
        print(f"  LLM裁判通过率 (LLM-J): {report.llm_judge_rate:.2%}  ({lj_ok}/{lj_valid})")
    print(f"  平均耗时: {report.avg_elapsed_seconds:.1f}s  "
          f"平均工具调用: {report.avg_tool_calls:.1f}次")
    print()

    print("─── 分行业 ───")
    print(f"  {'行业':<8} {'题数':>4} {'EM':>6} {'EM%':>8} {'CM':>6} {'CM%':>8}")
    for ind, stats in sorted(report.per_industry.items()):
        print(f"  {ind:<8} {stats['total']:>4} "
              f"{stats['exact_match']:>6} {stats['exact_match_rate']:>7.1%} "
              f"{stats['contains_match']:>6} {stats['contains_match_rate']:>7.1%}")
    print()

    print("─── 分难度 ───")
    print(f"  {'难度':<12} {'题数':>4} {'EM':>6} {'EM%':>8} {'CM':>6} {'CM%':>8}")
    for diff, stats in sorted(report.per_difficulty.items()):
        print(f"  {diff:<12} {stats['total']:>4} "
              f"{stats['exact_match']:>6} {stats['exact_match_rate']:>7.1%} "
              f"{stats['contains_match']:>6} {stats['contains_match_rate']:>7.1%}")
    print()

    print("─── 分能力 ───")
    print(f"  {'能力':<8} {'题数':>4} {'EM':>6} {'EM%':>8} {'CM':>6} {'CM%':>8}")
    for cap, stats in sorted(report.per_capability.items()):
        print(f"  {cap:<8} {stats['total']:>4} "
              f"{stats['exact_match']:>6} {stats['exact_match_rate']:>7.1%} "
              f"{stats['contains_match']:>6} {stats['contains_match_rate']:>7.1%}")
    print()

    print("─── 逐题明细 ───")
    for r in report.results:
        status = "OK" if r.exact_match else ("~~" if r.contains_match else "X")
        err = f" [ERR: {r.error}]" if r.error else ""
        print(f"  {status} [{r.id:>3}] {r.industry} 难度{r.difficulty} "
              f"| GT: {r.ground_truth[:30]} | Pred: {r.prediction[:50]}{err}")
    print()


def save_report(report: EvalReport) -> str:
    """保存评测报告到文件。"""
    os.makedirs(RESULTS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    # JSON 完整报告
    json_path = os.path.join(RESULTS_DIR, f"eval_report_{ts}.json")
    report_dict = asdict(report)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report_dict, f, ensure_ascii=False, indent=2)

    # CSV 简表
    csv_path = os.path.join(RESULTS_DIR, f"eval_report_{ts}.csv")
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("id,industry,difficulty,capability,ground_truth,prediction,exact_match,contains_match,tool_calls,elapsed,error\n")
        for r in report.results:
            pred_short = r.prediction[:200].replace("\n", "\\n").replace(",", ";")
            gt_short = r.ground_truth.replace(",", ";")
            f.write(f"{r.id},{r.industry},{r.difficulty},{r.capability},"
                    f"{gt_short},{pred_short},{r.exact_match},{r.contains_match},"
                    f"{r.tool_calls_count},{r.elapsed_seconds:.1f},{r.error or ''}\n")

    print(f"  报告已保存: {json_path}")
    print(f"  CSV 已保存: {csv_path}")
    return json_path


# ─── 入口 ────────────────────────────────────────────────────────────

def load_questions(
    ids: Optional[List[int]] = None,
    difficulty: Optional[int] = None,
    industry: Optional[str] = None,
    limit: Optional[int] = None,
) -> List[dict]:
    """加载并筛选测试题目。"""
    with open(TEST_DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    questions = data["questions"]

    if ids:
        questions = [q for q in questions if q["id"] in ids]
    if difficulty is not None:
        questions = [q for q in questions if q["difficulty"] == difficulty]
    if industry:
        questions = [q for q in questions if q["industry"] == industry]
    if limit:
        questions = questions[:limit]

    return questions


def main():
    parser = argparse.ArgumentParser(description="FinGAIA 评测框架 - TradingCC")
    parser.add_argument("--ids", type=str, help="指定题目ID，逗号分隔 (如: 9,16,17)")
    parser.add_argument("--difficulty", type=int, choices=[1, 2, 3], help="筛选难度等级")
    parser.add_argument("--industry", type=str, help="筛选行业 (如: 证券/期货/银行)")
    parser.add_argument("--limit", type=int, help="限制评测题目数量")
    parser.add_argument("--dry-run", action="store_true", help="不实际调用LLM，只验证流程")
    parser.add_argument("--llm-judge", action="store_true",
                        help="启用LLM裁判评估（对EM未通过的题目额外调用LLM判断语义正确性）")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细日志")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    ids = None
    if args.ids:
        ids = [int(x.strip()) for x in args.ids.split(",")]

    questions = load_questions(ids=ids, difficulty=args.difficulty,
                               industry=args.industry, limit=args.limit)
    if not questions:
        print("没有符合条件的题目")
        return

    print(f"=" * 70)
    print(f"  FinGAIA 评测 - TradingCC")
    print(f"  题目数: {len(questions)}")
    if args.dry_run:
        print(f"  模式: DRY RUN (不调用LLM)")
    print(f"=" * 70)

    components = init_tradingcc()
    print(f"  模型: {components['model_name']}")
    print(f"  工具: {len(components['registry'].list_tools())} 个已注册")
    print()

    results = run_eval(questions, components, dry_run=args.dry_run, use_llm_judge=args.llm_judge)
    report = compute_metrics(results, components["model_name"])
    print_report(report)
    save_report(report)


if __name__ == "__main__":
    main()
