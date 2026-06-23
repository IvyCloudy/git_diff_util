import os
import subprocess
from pathlib import Path


IGNORE_PREFIXES = (
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "go.sum",
    ".min.js",
    ".min.css",
)

# 避免 Windows 控制台编码影响 git 子进程
_GIT_ENV = {
    **os.environ,
    "GIT_TERMINAL_PROMPT": "0",
    "PYTHONIOENCODING": "utf-8",
}


def _decode_bytes(data: bytes | None) -> str:
    """Windows 上 git 可能输出 UTF-8 或 GBK，逐编码尝试。"""
    if not data:
        return ""
    for encoding in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def run_git(args: list[str], repo_path: Path) -> str:
    """执行 git 命令，兼容 Windows 非 UTF-8 输出。"""
    # core.quotepath=false：中文路径不转义；logOutputEncoding：尽量 UTF-8
    full_args = [
        "-c",
        "core.quotepath=false",
        "-c",
        "i18n.logOutputEncoding=utf-8",
        *args,
    ]
    result = subprocess.run(
        ["git", *full_args],
        cwd=repo_path,
        capture_output=True,
        check=False,
        env=_GIT_ENV,
    )
    stdout = _decode_bytes(result.stdout)
    stderr = _decode_bytes(result.stderr)
    if result.returncode != 0:
        msg = stderr.strip() or stdout.strip() or f"exit code {result.returncode}"
        raise RuntimeError(f"git {' '.join(args)} failed: {msg}")
    return stdout


def ref_exists(repo_path: Path, ref: str) -> bool:
    try:
        run_git(["rev-parse", "--verify", ref], repo_path)
        return True
    except RuntimeError:
        return False


def resolve_ref(repo_path: Path, ref: str, short: int = 12) -> str:
    """将分支/tag/commit 解析为完整 hash。"""
    full = run_git(["rev-parse", ref], repo_path).strip()
    return full[:short] if short else full


DEFAULT_DIFF_MODE = "two-dot"


def diff_range(base_ref: str, head_ref: str, mode: str = DEFAULT_DIFF_MODE) -> str:
    """
    生成 git diff 范围字符串。

    - two-dot   (A..B):  从 A 直接到 B（默认，适合 commit / 线性对比）
    - three-dot (A...B): 从 merge-base(A,B) 到 B，适合分叉分支对比
    """
    if mode == "two-dot":
        return f"{base_ref}..{head_ref}"
    if mode == "three-dot":
        return f"{base_ref}...{head_ref}"
    raise ValueError(f"未知 diff 模式: {mode!r}，请用 two-dot 或 three-dot")


def list_remote_branches(repo_path: Path, limit: int = 15) -> list[str]:
    try:
        out = run_git(["branch", "-r", "--format=%(refname:short)"], repo_path)
    except RuntimeError:
        return []
    branches = [b.strip() for b in out.splitlines() if b.strip() and "HEAD" not in b]
    return branches[:limit]


def validate_refs(repo_path: Path, base_ref: str, head_ref: str) -> None:
    """校验 git 引用存在（支持分支 / tag / commit hash / HEAD 等）。"""
    repo_path = repo_path.resolve()
    missing: list[str] = []
    for name, ref in (("base", base_ref), ("head", head_ref)):
        if not ref_exists(repo_path, ref):
            missing.append(f"  --{name} {ref!r}")

    if not missing:
        return

    hints = [
        "Git 引用不存在（--base / --head 均可填：分支名、tag、commit hash、HEAD）：",
        *missing,
        "",
        "请在目标仓库里执行：",
        f"  cd {repo_path}",
        "  git branch -a",
        "  git log --oneline -10",
        "  git rev-parse --verify <commit-hash>",
        "",
        "示例（commit hash）：",
        "  python main.py --base abc1234 --head def5678 --diff-mode two-dot --repo .",
        "",
        "常见情况：",
        "  - 默认分支是 master 而不是 main → --base origin/master",
        "  - 只有本地分支 → --base main（不要 origin/ 前缀）",
        "  - 远端未拉取 → git fetch origin",
    ]
    remotes = list_remote_branches(repo_path)
    if remotes:
        hints.append("")
        hints.append("当前可见的远端分支（部分）：")
        hints.extend(f"  - {b}" for b in remotes)

    raise ValueError("\n".join(hints))


def collect_diff(
    repo_path: Path,
    base_ref: str,
    head_ref: str,
    diff_mode: str = DEFAULT_DIFF_MODE,
) -> tuple[str, list[str]]:
    """收集两引用之间的 diff，返回摘要与按文件分块的内容。"""
    repo_path = repo_path.resolve()
    if not (repo_path / ".git").exists():
        raise FileNotFoundError(f"Not a git repository: {repo_path}")

    validate_refs(repo_path, base_ref, head_ref)
    range_spec = diff_range(base_ref, head_ref, diff_mode)
    range_label = ".." if diff_mode == "two-dot" else "..."

    stat = run_git(["diff", "--stat", range_spec], repo_path)
    names = run_git(["diff", "--name-only", range_spec], repo_path)
    files = [f for f in names.strip().splitlines() if f and not _should_ignore(f)]

    chunks: list[str] = []
    for path in files:
        try:
            patch = run_git(["diff", range_spec, "--", path], repo_path)
        except RuntimeError as e:
            chunks.append(f"### {path}\n```\n(diff 读取失败: {e})\n```")
            continue
        if patch and patch.strip():
            chunks.append(f"### {path}\n```diff\n{patch}\n```")

    base_rev = resolve_ref(repo_path, base_ref)
    head_rev = resolve_ref(repo_path, head_ref)
    summary = (
        f"## Diff stat ({base_ref}{range_label}{head_ref})\n"
        f"## Resolved: {base_rev} {range_label} {head_rev}\n\n{stat}\n\n"
        f"## Changed files ({len(files)})\n"
    )
    summary += "\n".join(f"- {f}" for f in files) if files else "(none)"

    return summary, _group_chunks(chunks)


def short_diff_summary(full_summary: str, max_files: int = 40) -> str:
    """压缩全局摘要，仅保留变更文件列表，减小 LLM prompt 体积。"""
    lines: list[str] = []
    for line in full_summary.splitlines():
        if line.startswith("## Changed files"):
            lines.append(line)
        elif line.startswith("- "):
            lines.append(line)
    if not lines:
        return full_summary[:800]
    header = lines[0] if lines[0].startswith("##") else "## Changed files"
    files = [ln for ln in lines if ln.startswith("- ")]
    if len(files) > max_files:
        files = files[:max_files] + [f"- ... 另有 {len(files) - max_files} 个文件"]
    return header + "\n" + "\n".join(files)


def _should_ignore(path: str) -> bool:
    lower = path.lower()
    return any(lower.endswith(s) or s in lower for s in IGNORE_PREFIXES)


def _group_chunks(chunks: list[str], max_chars: int = 12_000) -> list[str]:
    """将多个文件 patch 合并为适合 LLM 上下文的块。"""
    if not chunks:
        return []

    groups: list[str] = []
    current: list[str] = []
    size = 0

    for chunk in chunks:
        if size + len(chunk) > max_chars and current:
            groups.append("\n\n".join(current))
            current = []
            size = 0
        current.append(chunk)
        size += len(chunk)

    if current:
        groups.append("\n\n".join(current))

    return groups
