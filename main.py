#!/usr/bin/env python3
"""CLI：比对 git 分支 diff，生成测试要点"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# 允许直接 python main.py 运行
sys.path.insert(0, str(Path(__file__).parent / "src"))

from git_test_points.graph import run  # noqa: E402


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="分析 git diff 并生成测试要点（支持分支名 / tag / commit hash）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 分支对比（merge-base，需显式指定 three-dot）
  python main.py --base origin/uat --head HEAD --diff-mode three-dot --repo /path/to/repo

  # 两个 commit 直接对比（默认 two-dot）
  python main.py --base abc1234 --head def5678 --repo /path/to/repo

  # 短 hash 也可
  python main.py --base a1b2c3d --head e4f5g6h --diff-mode two-dot --repo .
        """,
    )
    parser.add_argument(
        "--base",
        default="origin/main",
        help="基准引用：分支名 / tag / commit hash（默认 origin/main）",
    )
    parser.add_argument(
        "--head",
        default="HEAD",
        help="目标引用：分支名 / tag / commit hash（默认 HEAD）",
    )
    parser.add_argument(
        "--diff-mode",
        choices=("three-dot", "two-dot"),
        default="two-dot",
        help="two-dot: A..B 直接对比(默认); three-dot: A...B merge-base 分支对比",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Git 仓库路径（默认当前目录）",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="输出 Markdown 文件路径（默认 output/test-points-<timestamp>.md）",
    )
    parser.add_argument(
        "--max-chunks",
        type=int,
        default=0,
        help="仅处理前 N 个 diff 块（0=全部，用于调试）",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="并行分析块数（默认 3，或环境变量 PARALLEL_WORKERS）",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="禁用断点续传，不读取已有检查点",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="清除当前任务检查点后重新开始",
    )
    args = parser.parse_args()

    if not __import__("os").getenv("OPENAI_API_KEY"):
        print("错误: 请设置 OPENAI_API_KEY（可复制 .env.example 为 .env）", file=sys.stderr)
        return 1

    model = __import__("os").getenv("OPENAI_MODEL", "gpt-4o-mini")
    print(f"分析 {args.base} ... {args.head} @ {args.repo} [{args.diff_mode}]")
    resume = not args.no_resume
    workers = args.workers or int(__import__("os").getenv("PARALLEL_WORKERS", "3"))
    thinking_off = __import__("os").getenv("DISABLE_THINKING", "true").lower() in (
        "1",
        "true",
        "yes",
    )
    if resume:
        print("断点续传: 开启（异常后重跑将跳过已完成块；--fresh 可强制重来）", flush=True)
    print(
        f"模型: {model} | 并行 workers={workers} | 思考模式: {'关' if thinking_off else '开'}",
        flush=True,
    )
    try:
        report = run(
            args.base,
            args.head,
            args.repo,
            max_chunks=args.max_chunks,
            parallel_workers=workers,
            diff_mode=args.diff_mode,
            resume=resume,
            fresh=args.fresh,
        )
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        print(f"\n错误:\n{e}", file=sys.stderr)
        return 1

    out = args.output
    if not out:
        out_dir = Path("output")
        out_dir.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        out = str(out_dir / f"test-points-{ts}.md")

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"已写入: {out_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
