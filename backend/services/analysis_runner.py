"""分析运行器：复用 git_test_points 核心逻辑，支持 Markdown / CSV 两种输出"""

import asyncio
import csv
import io
import json
import os
import re
import sys
from pathlib import Path

_src = Path(__file__).resolve().parent.parent.parent / "src"
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from git_test_points.git import collect_diff, resolve_ref, short_diff_summary
from git_test_points.prompts import (
    ANALYZE_CHUNK_TEMPLATE,
    MERGE_REPORT_TEMPLATE,
    SYSTEM_PROMPT,
)
from backend.services.prompts import (
    CSV_CHUNK_TEMPLATE,
    CSV_MERGE_TEMPLATE,
    CSV_SYSTEM_PROMPT,
)
from backend.services.cancel_manager import is_cancelled


def _thinking_disabled() -> bool:
    return os.getenv("DISABLE_THINKING", "true").lower() in ("1", "true", "yes")


def _create_llm() -> ChatOpenAI:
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


# ── progress callback ─────────────────────────────

class ProgressCallback:
    def __init__(self):
        self._loop: asyncio.AbstractEventLoop | None = None
        self._handlers: list = []

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def add_handler(self, handler) -> None:
        self._handlers.append(handler)

    def __call__(self, task_id: str, **kwargs) -> None:
        if self._loop and self._loop.is_running():
            for h in self._handlers:
                asyncio.run_coroutine_threadsafe(h(task_id, **kwargs), self._loop)


_progress_callback = ProgressCallback()


def get_progress_callback() -> ProgressCallback:
    return _progress_callback


# ── JSON 解析工具 ─────────────────────────────────

def _extract_json(text: str) -> list[dict] | None:
    """从 LLM 返回的文本中提取 JSON 数组"""
    # 尝试直接解析
    for attempt in range(3):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        if attempt == 0:
            # 去掉 markdown 代码块包裹
            m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
            if m:
                text = m.group(1).strip()
        elif attempt == 1:
            # 提取第一个 [ 到最后一个 ]
            s = text.find("[")
            e = text.rfind("]")
            if s != -1 and e != -1 and e > s:
                text = text[s:e + 1]
    return None


def _json_to_csv(cases: list[dict]) -> str:
    """将测试用例 JSON 数组转为 CSV 字符串"""
    headers = ["案例路径", "案例名称", "描述", "前置条件", "步骤描述", "预期结果", "优先级", "用例类型"]
    field_map = {
        "案例路径": "path",
        "案例名称": "name",
        "描述": "description",
        "前置条件": "precondition",
        "步骤描述": "steps",
        "预期结果": "expected",
        "优先级": "priority",
        "用例类型": "type",
    }
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for c in cases:
        row = [c.get(field_map[h], "") for h in headers]
        writer.writerow(row)
    return buf.getvalue()


# ── AnalysisRunner ────────────────────────────────

class AnalysisRunner:
    """在后台线程中运行完整分析流程"""

    def __init__(self, task_id: str, callback: ProgressCallback):
        self.task_id = task_id
        self.callback = callback
        self._llm = _create_llm()
        self._last_progress = 0

    def _update(self, **kwargs) -> None:
        if "progress" in kwargs:
            self._last_progress = kwargs["progress"]
        self.callback(self.task_id, **kwargs)

    def _check_cancelled(self) -> bool:
        """返回 True 表示已被取消"""
        cancelled = is_cancelled(self.task_id)
        if cancelled:
            self._update(status="cancelled", current_step="用户已取消", progress=self._last_progress or 0)
        return cancelled

    # ── Markdown 模式 ──────────────────────────────

    def run(
        self,
        base_ref: str,
        head_ref: str,
        repo_path: str,
        diff_mode: str = "two-dot",
        max_chunks: int = 0,
        workers: int = 3,
    ) -> str:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        repo = Path(repo_path)

        self._update(status="collecting", current_step="正在收集 Git diff...", progress=5, chunks_total=0, chunks_done=0)

        try:
            base_rev = resolve_ref(repo, base_ref)
            head_rev = resolve_ref(repo, head_ref)
        except Exception:
            base_rev = base_ref
            head_rev = head_ref

        summary, chunks = collect_diff(repo, base_ref, head_ref, diff_mode=diff_mode)
        summary_short = short_diff_summary(summary)
        if max_chunks > 0:
            chunks = chunks[:max_chunks]
        total = len(chunks)

        self._update(status="analyzing", current_step=f"diff 收集完成：{total} 个代码块", progress=10, chunks_total=total, chunks_done=0, diff_summary=summary)

        if self._check_cancelled():
            return ""

        if not chunks:
            report = "# 测试要点\n\n无变更或 diff 为空，无需生成测试要点。"
            self._update(status="done", current_step="完成", progress=100, report=report)
            return report

        def _analyze_one(idx: int, chunk: str) -> tuple[int, str]:
            prompt = ANALYZE_CHUNK_TEMPLATE.format(base_ref=base_ref, head_ref=head_ref, index=idx + 1, total=total, diff_summary=summary_short or summary, chunk=chunk)
            response = self._llm.invoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
            return idx, response.content or ""

        test_points_map: dict[str, str] = {}
        workers_count = max(1, min(workers, total))
        done_count = 0

        with ThreadPoolExecutor(max_workers=workers_count) as pool:
            futures = {pool.submit(_analyze_one, i, chunks[i]): i for i in range(total)}
            for fut in as_completed(futures):
                if self._check_cancelled():
                    pool.shutdown(wait=False, cancel_futures=True)
                    return ""
                idx = futures[fut]
                i, content = fut.result()
                test_points_map[str(i)] = content
                done_count += 1
                progress = 10 + int(75 * done_count / total)
                self._update(status="analyzing", current_step=f"正在分析: {done_count}/{total} 块", progress=progress, chunks_total=total, chunks_done=done_count)

        if self._check_cancelled():
            return ""

        self._update(status="merging", current_step="正在合并测试要点...", progress=88, chunks_total=total, chunks_done=total)

        ordered = [test_points_map[str(i)] for i in range(total)]
        joined = "\n\n---\n\n".join(f"### 块 {i + 1}\n{pt}" for i, pt in enumerate(ordered))
        merge_prompt = MERGE_REPORT_TEMPLATE.format(base_ref=base_ref, head_ref=head_ref, joined_points=joined)
        response = self._llm.invoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=merge_prompt)])
        report = response.content or ""

        report = (
            f"## 分析范围\n"
            f"- 基准引用: `{base_ref}` ({base_rev})\n"
            f"- 目标引用: `{head_ref}` ({head_rev})\n"
            f"- Diff 模式: `{diff_mode}`\n"
            f"- 变更文件: {total} 个代码块\n\n"
            f"---\n\n{report}"
        )

        self._update(status="done", current_step="完成", progress=100, report=report)
        return report

    # ── CSV 模式 ───────────────────────────────────

    def run_csv(
        self,
        base_ref: str,
        head_ref: str,
        repo_path: str,
        diff_mode: str = "two-dot",
        max_chunks: int = 0,
        workers: int = 3,
    ) -> str:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        repo = Path(repo_path)

        self._update(status="collecting", current_step="正在收集 Git diff...", progress=5)

        try:
            base_rev = resolve_ref(repo, base_ref)
            head_rev = resolve_ref(repo, head_ref)
        except Exception:
            base_rev = base_ref
            head_rev = head_ref

        summary, chunks = collect_diff(repo, base_ref, head_ref, diff_mode=diff_mode)
        summary_short = short_diff_summary(summary)
        if max_chunks > 0:
            chunks = chunks[:max_chunks]
        total = len(chunks)

        self._update(status="analyzing", current_step=f"diff 收集完成：{total} 块，生成 CSV 测试用例...", progress=10, chunks_total=total, chunks_done=0, diff_summary=summary)

        if self._check_cancelled():
            return ""

        if not chunks:
            report = "\ufeff案例路径,案例名称,描述,前置条件,步骤描述,预期结果,优先级,用例类型\n（无变更）\n"
            self._update(status="done", current_step="完成", progress=100, report=report)
            return report

        def _analyze_csv_one(idx: int, chunk: str) -> tuple[int, list[dict]]:
            prompt = CSV_CHUNK_TEMPLATE.format(base_ref=base_ref, head_ref=head_ref, index=idx + 1, total=total, diff_summary=summary_short or summary, chunk=chunk)
            response = self._llm.invoke([SystemMessage(content=CSV_SYSTEM_PROMPT), HumanMessage(content=prompt)])
            content = response.content or "[]"
            cases = _extract_json(content) or []
            return idx, cases

        all_cases_map: dict[str, list[dict]] = {}
        workers_count = max(1, min(workers, total))
        done_count = 0

        with ThreadPoolExecutor(max_workers=workers_count) as pool:
            futures = {pool.submit(_analyze_csv_one, i, chunks[i]): i for i in range(total)}
            for fut in as_completed(futures):
                if self._check_cancelled():
                    pool.shutdown(wait=False, cancel_futures=True)
                    return ""
                idx = futures[fut]
                i, cases = fut.result()
                all_cases_map[str(i)] = cases
                done_count += 1
                progress = 10 + int(70 * done_count / total)
                self._update(status="analyzing", current_step=f"正在分析: {done_count}/{total} 块", progress=progress, chunks_total=total, chunks_done=done_count)

        if self._check_cancelled():
            return ""

        # 合并所有块
        self._update(status="merging", current_step="正在合并/去重测试用例...", progress=82, chunks_total=total, chunks_done=total)

        all_cases: list[dict] = []
        for i in range(total):
            all_cases.extend(all_cases_map.get(str(i), []))

        # 如果用例较多，用 LLM 合并去重
        if len(all_cases) > 20:
            joined_cases = json.dumps(all_cases, ensure_ascii=False, indent=2)
            merge_prompt = CSV_MERGE_TEMPLATE.format(base_ref=base_ref, head_ref=head_ref, joined_cases=joined_cases)
            response = self._llm.invoke([SystemMessage(content=CSV_SYSTEM_PROMPT), HumanMessage(content=merge_prompt)])
            merged = _extract_json(response.content or "[]")
            if merged and len(merged) > 0:
                all_cases = merged

        self._update(status="merging", current_step=f"正在生成 CSV（共 {len(all_cases)} 条用例）...", progress=92)

        csv_content = _json_to_csv(all_cases)

        # 生成简洁 Markdown 摘要
        summary_md = (
            f"# 测试要点报告 (CSV)\n\n"
            f"- 基准引用: `{base_ref}` ({base_rev})\n"
            f"- 目标引用: `{head_ref}` ({head_rev})\n"
            f"- 总用例数: {len(all_cases)} 条\n"
            f"- 生成时间: {__import__('datetime').datetime.now().isoformat()}\n\n"
            f"---\n"
        )
        for c in all_cases:
            summary_md += f"- [{c.get('priority', '-')}] {c.get('path', c.get('name', '-'))}: {c.get('description', '')}\n"

        self._update(status="done", current_step=f"完成（{len(all_cases)} 条用例）", progress=100, report=csv_content, diff_summary=summary_md)
        return csv_content
