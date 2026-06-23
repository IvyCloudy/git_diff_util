#!/usr/bin/env python3
"""分步排查：git diff 收集 / 单块 LLM / 完整流程"""

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from git_test_points.git import collect_diff
from git_test_points.prompts import ANALYZE_CHUNK_TEMPLATE, SYSTEM_PROMPT


REPO = "/Users/hzh/projects/github/opencode"
BASE = "origin/production"
HEAD = "dev"


def timed(label: str):
    t0 = time.time()

    def done():
        print(f"  [{label}] {time.time() - t0:.1f}s", flush=True)

    return done


def main():
    print("=== 1. collect_diff ===", flush=True)
    fin = timed("collect_diff")
    summary, chunks = collect_diff(Path(REPO), BASE, HEAD)
    fin()
    print(f"  chunks={len(chunks)}, summary={len(summary)} chars", flush=True)
    for i, c in enumerate(chunks):
        print(f"    chunk{i+1}: {len(c)} chars", flush=True)

    if not chunks:
        print("无 diff，退出")
        return

    print("\n=== 2. 小 prompt 探活（无 diff）===", flush=True)
    llm = ChatOpenAI(
        model=os.getenv("OPENAI_MODEL"),
        api_key=os.getenv("OPENAI_API_KEY"),
        base_url=os.getenv("OPENAI_BASE_URL"),
        timeout=60,
        max_retries=0,
    )
    fin = timed("ping")
    r = llm.invoke([HumanMessage(content="只回复: pong")])
    fin()
    print(f"  回复: {(r.content or '')[:60]}", flush=True)

    print("\n=== 3. 第 1 块完整 prompt（与正式流程相同）===", flush=True)
    prompt = ANALYZE_CHUNK_TEMPLATE.format(
        base_ref=BASE,
        head_ref=HEAD,
        index=1,
        total=len(chunks),
        diff_summary=summary,
        chunk=chunks[0],
    )
    print(f"  prompt 总长度: {len(prompt)} 字符", flush=True)
    fin = timed("chunk1_llm")
    try:
        r = llm.invoke(
            [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)],
        )
        fin()
        print(f"  输出长度: {len(r.content or '')} 字符", flush=True)
        print(f"  预览:\n{(r.content or '')[:400]}...", flush=True)
    except Exception as e:
        fin()
        print(f"  失败: {type(e).__name__}: {e}", flush=True)
        raise


if __name__ == "__main__":
    main()
