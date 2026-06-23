import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph

from git_test_points.checkpoint import CheckpointStore, diff_fingerprint
from git_test_points.git import DEFAULT_DIFF_MODE, collect_diff, resolve_ref, short_diff_summary
from git_test_points.prompts import (
    ANALYZE_CHUNK_TEMPLATE,
    MERGE_REPORT_TEMPLATE,
    SYSTEM_PROMPT,
)
from git_test_points.state import GraphState

_store: CheckpointStore | None = None
_ckpt_lock = threading.Lock()


def _log(msg: str, *, err: bool = False) -> None:
    print(msg, flush=True, file=sys.stderr if err else sys.stdout)


def _get_store(state: GraphState) -> CheckpointStore:
    global _store
    if _store is None:
        _store = CheckpointStore()
    return _store


def _ordered_points(test_points_map: dict[str, str], total: int) -> list[str]:
    return [test_points_map[str(i)] for i in range(total) if str(i) in test_points_map]


def _thinking_disabled() -> bool:
    return os.getenv("DISABLE_THINKING", "true").lower() in ("1", "true", "yes")


def _llm() -> ChatOpenAI:
    timeout = int(os.getenv("OPENAI_TIMEOUT", "300"))
    kwargs: dict = {
        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "api_key": os.getenv("OPENAI_API_KEY"),
        "base_url": os.getenv("OPENAI_BASE_URL"),
        "temperature": 0.2,
        "timeout": timeout,
        "max_retries": 2,
    }
    if _thinking_disabled():
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    return ChatOpenAI(**kwargs)


def _persist(state: GraphState, **extra) -> None:
    store = _get_store(state)
    tpm = state.get("test_points_map") or {}
    total = len(state.get("diff_chunks") or [])
    payload = {
        "base_ref": state["base_ref"],
        "head_ref": state["head_ref"],
        "repo_path": state["repo_path"],
        "fingerprint": state.get("fingerprint", ""),
        "max_chunks": state.get("max_chunks") or 0,
        "chunk_index": len(tpm),
        "total_chunks": total,
        "test_points_map": tpm,
        "test_points": _ordered_points(tpm, total),
        "status": extra.get("status", "analyzing"),
        "final_report": state.get("final_report") or "",
    }
    with _ckpt_lock:
        store.save(payload)


def _load_test_points_map(saved: dict) -> dict[str, str]:
    tpm = dict(saved.get("test_points_map") or {})
    if not tpm and saved.get("test_points"):
        tpm = {str(i): v for i, v in enumerate(saved["test_points"])}
    return tpm


def collect_diff_node(state: GraphState) -> dict:
    repo = Path(state["repo_path"])
    diff_mode = state.get("diff_mode") or DEFAULT_DIFF_MODE
    _log("→ 收集 git diff ...")
    try:
        base_rev = resolve_ref(repo, state["base_ref"])
        head_rev = resolve_ref(repo, state["head_ref"])
        _log(f"  引用: {state['base_ref']} ({base_rev}) → {state['head_ref']} ({head_rev})")
        _log(f"  模式: {diff_mode} ({'A..B 直接对比' if diff_mode == 'two-dot' else 'A...B 分支对比'})")
    except RuntimeError:
        pass
    summary, chunks = collect_diff(
        repo, state["base_ref"], state["head_ref"], diff_mode=diff_mode
    )
    fingerprint = diff_fingerprint(
        repo, state["base_ref"], state["head_ref"], diff_mode=diff_mode
    )

    max_chunks = state.get("max_chunks") or 0
    if max_chunks > 0:
        chunks = chunks[:max_chunks]

    test_points_map: dict[str, str] = {}
    store = _get_store(state)

    if state.get("fresh"):
        store.clear()
        _log("  已清除旧检查点（--fresh）")
    elif state.get("resume", True):
        saved = store.load()
        if saved:
            if saved.get("fingerprint") != fingerprint:
                _log("  检查点与当前 diff 不一致（分支有新提交），将重新分析")
                store.clear()
            elif saved.get("total_chunks") and saved["total_chunks"] != len(chunks):
                _log(
                    f"  检查点块数不一致（存档 {saved['total_chunks']} vs 当前 {len(chunks)}），"
                    "将重新分析"
                )
                store.clear()
            elif saved.get("status") == "done" and saved.get("final_report"):
                _log("  检查点已有完整报告，跳过 LLM 直接输出")
                tpm = _load_test_points_map(saved)
                return {
                    "diff_summary": summary,
                    "diff_summary_short": short_diff_summary(summary),
                    "diff_chunks": chunks,
                    "fingerprint": fingerprint,
                    "chunk_index": len(chunks),
                    "test_points_map": tpm,
                    "test_points": _ordered_points(tpm, len(chunks)),
                    "final_report": saved["final_report"],
                }
            else:
                test_points_map = _load_test_points_map(saved)
                done = len(test_points_map)
                if done > 0:
                    _log(f"  断点续传：已完成 {done}/{len(chunks)} 块，将并行补齐剩余块")

    pending = len(chunks) - len(test_points_map)
    workers = state.get("parallel_workers") or int(os.getenv("PARALLEL_WORKERS", "3"))
    thinking = "关" if _thinking_disabled() else "开"
    _log(
        f"  完成：{len(chunks)} 个 diff 块，待分析 {pending} 块，"
        f"并行 workers={min(workers, max(pending, 1))}，思考模式={thinking}"
    )
    out = {
        "diff_summary": summary,
        "diff_summary_short": short_diff_summary(summary),
        "diff_chunks": chunks,
        "fingerprint": fingerprint,
        "chunk_index": len(test_points_map),
        "test_points_map": test_points_map,
        "test_points": _ordered_points(test_points_map, len(chunks)),
    }
    _persist({**state, **out}, status="analyzing")
    return out


def _analyze_one(idx: int, chunk: str, state: GraphState) -> tuple[int, str]:
    chunks = state["diff_chunks"]
    prompt = ANALYZE_CHUNK_TEMPLATE.format(
        base_ref=state["base_ref"],
        head_ref=state["head_ref"],
        index=idx + 1,
        total=len(chunks),
        diff_summary=state.get("diff_summary_short") or state["diff_summary"],
        chunk=chunk,
    )
    response = _llm().invoke(
        [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
    )
    return idx, response.content or ""


def analyze_parallel_node(state: GraphState) -> dict:
    if state.get("final_report"):
        return {}

    chunks = state["diff_chunks"]
    test_points_map = dict(state.get("test_points_map") or {})
    pending = [(i, chunks[i]) for i in range(len(chunks)) if str(i) not in test_points_map]

    if not pending:
        _log("  所有 diff 块已分析，进入合并")
        return {
            "test_points_map": test_points_map,
            "test_points": _ordered_points(test_points_map, len(chunks)),
            "chunk_index": len(chunks),
        }

    workers = state.get("parallel_workers") or int(os.getenv("PARALLEL_WORKERS", "3"))
    workers = max(1, min(workers, len(pending)))
    _log(
        f"→ 并行分析 {len(pending)} 块（workers={workers}，"
        f"思考模式={'关' if _thinking_disabled() else '开'}）..."
    )

    errors: list[Exception] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_run_chunk_task, idx, chunk, state): idx
            for idx, chunk in pending
        }
        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                i, content = fut.result()
                test_points_map[str(i)] = content
                merged = {**state, "test_points_map": test_points_map}
                _persist(merged, status="analyzing")
            except Exception as e:
                errors.append(e)
                _log(f"  ✗ 第 {idx + 1} 块失败: {e}", err=True)

    if errors:
        raise errors[0]

    _log(f"  ✓ 并行分析完成（{len(test_points_map)}/{len(chunks)} 块）")
    return {
        "test_points_map": test_points_map,
        "test_points": _ordered_points(test_points_map, len(chunks)),
        "chunk_index": len(chunks),
    }


def _run_chunk_task(idx: int, chunk: str, state: GraphState) -> tuple[int, str]:
    total = len(state["diff_chunks"])
    _log(f"  · 开始第 {idx + 1}/{total} 块（prompt≈{len(chunk)} 字符）...")
    t0 = time.time()
    try:
        i, content = _analyze_one(idx, chunk, state)
        _log(f"  ✓ 第 {i + 1}/{total} 块完成（{time.time() - t0:.0f}s）")
        return i, content
    except Exception:
        _log(f"  ✗ 第 {idx + 1}/{total} 块失败（{time.time() - t0:.0f}s）", err=True)
        raise


def merge_report(state: GraphState) -> dict:
    if state.get("final_report"):
        _log("  使用检查点中的完整报告")
        return {}

    chunks = state["diff_chunks"]
    test_points_map = state.get("test_points_map") or {}
    ordered = _ordered_points(test_points_map, len(chunks))

    if not ordered:
        report = "# 测试要点\n\n无变更或 diff 为空，无需生成测试要点。"
        return {"final_report": report}

    joined = "\n\n---\n\n".join(
        f"### 块 {i + 1}\n{pt}" for i, pt in enumerate(ordered)
    )
    prompt = MERGE_REPORT_TEMPLATE.format(
        base_ref=state["base_ref"],
        head_ref=state["head_ref"],
        joined_points=joined,
    )

    _log(f"→ LLM 合并报告（prompt≈{len(prompt)} 字符）...")
    t0 = time.time()
    try:
        response = _llm().invoke(
            [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
        )
    except Exception as e:
        _log(f"  ✗ 合并失败（{time.time() - t0:.0f}s）: {e}", err=True)
        raise
    _log(f"  ✓ 合并完成（{time.time() - t0:.0f}s）")

    out = {
        "final_report": response.content,
        "messages": [HumanMessage(content=prompt), response],
    }
    merged = {**state, **out}
    _persist(merged, status="done")
    return out


def build_graph():
    """收集 diff → 并行分析多块 → 合并报告"""
    builder = StateGraph(GraphState)

    builder.add_node("collect_diff", collect_diff_node)
    builder.add_node("analyze_parallel", analyze_parallel_node)
    builder.add_node("merge_report", merge_report)

    builder.add_edge(START, "collect_diff")
    builder.add_edge("collect_diff", "analyze_parallel")
    builder.add_edge("analyze_parallel", "merge_report")
    builder.add_edge("merge_report", END)

    return builder.compile()


def run(
    base_ref: str,
    head_ref: str,
    repo_path: str = ".",
    max_chunks: int = 0,
    parallel_workers: int = 0,
    diff_mode: str = DEFAULT_DIFF_MODE,
    resume: bool = True,
    fresh: bool = False,
    checkpoint_dir: str | Path = "output/.checkpoints",
) -> str:
    global _store
    from git_test_points.checkpoint import checkpoint_key

    if parallel_workers <= 0:
        parallel_workers = int(os.getenv("PARALLEL_WORKERS", "3"))

    _store = CheckpointStore(checkpoint_dir)
    _store.bind(checkpoint_key(repo_path, base_ref, head_ref, diff_mode))

    graph = build_graph()
    result = graph.invoke(
        {
            "base_ref": base_ref,
            "head_ref": head_ref,
            "repo_path": repo_path,
            "diff_mode": diff_mode,
            "diff_summary": "",
            "diff_summary_short": "",
            "diff_chunks": [],
            "fingerprint": "",
            "chunk_index": 0,
            "max_chunks": max_chunks,
            "parallel_workers": parallel_workers,
            "resume": resume,
            "fresh": fresh,
            "test_points_map": {},
            "test_points": [],
            "messages": [],
            "final_report": "",
        }
    )
    return result["final_report"]
