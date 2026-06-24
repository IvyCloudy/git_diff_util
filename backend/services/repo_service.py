"""Git 仓库管理：项目扫描 + commit 历史 + 克隆"""

import os
import re
import subprocess
from pathlib import Path

from backend.services import config_service

_ENV = {
    **os.environ,
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "true",
    "GIT_SSH_COMMAND": "ssh -o StrictHostKeyChecking=accept-new -o BatchMode=yes",
    "PYTHONIOENCODING": "utf-8",
}


def get_projects_root() -> Path:
    return config_service.get_projects_root()


def scan_projects(username: str = "", is_admin: bool = False) -> list[dict]:
    """扫描 GIT_PROJECTS_ROOT 下 Git 仓库

    - 管理员: 扫描根目录 + {username} 子目录（去重）
    - 普通用户: 仅扫描 {username} 子目录
    """
    root = get_projects_root()
    dirs_to_scan: list[Path] = []

    if is_admin:
        # 管理员：根目录 + 用户子目录
        if root.exists():
            dirs_to_scan.append(root)
        if username:
            user_dir = root / username
            if user_dir.exists() and user_dir != root:
                dirs_to_scan.append(user_dir)
    else:
        # 普通用户：仅用户子目录
        if username:
            user_dir = root / username
            if user_dir.exists():
                dirs_to_scan.append(user_dir)

    if not dirs_to_scan:
        return []

    seen: set[str] = set()
    projects: list[dict] = []
    for scan_dir in dirs_to_scan:
        for entry in sorted(scan_dir.iterdir()):
            if not entry.is_dir():
                continue
            if (entry / ".git").exists():
                name = entry.name
                if name in seen:
                    continue
                seen.add(name)
                projects.append({
                    "name": name,
                    "path": str(entry.resolve()),
                })
    return projects


def list_branches(project_path: str) -> list[str]:
    """列出本地仓库的所有分支"""
    repo = Path(project_path)
    if not (repo / ".git").exists():
        raise FileNotFoundError(f"不是 Git 仓库: {project_path}")

    result = subprocess.run(
        ["git", "branch", "--format=%(refname:short)"],
        cwd=repo,
        capture_output=True,
        check=False,
        env=_ENV,
    )
    stdout = _decode(result.stdout)
    if result.returncode != 0:
        raise RuntimeError(f"git branch 失败: {_decode(result.stderr) or stdout}")
    return [b.strip() for b in stdout.strip().splitlines() if b.strip()]


def list_remote_branches(git_url: str) -> list[str]:
    """通过 ls-remote 获取远端仓库分支列表"""
    result = subprocess.run(
        ["git", "ls-remote", "--heads", git_url],
        capture_output=True,
        check=False,
        env=_ENV,
        timeout=60,
    )
    stdout = _decode(result.stdout)
    if result.returncode != 0:
        stderr = _decode(result.stderr).lower()
        if "authentication failed" in stderr or "could not read username" in stderr:
            raise RuntimeError(
                "远程仓库需要认证，请确认已配置 SSH Key 或使用公开仓库地址。"
                " SSH 仓库格式：git@github.com:user/repo.git"
            )
        raise RuntimeError(f"访问远程仓库失败: {_decode(result.stderr) or stdout}")

    pattern = re.compile(r"refs/heads/(.+)$")
    branches: list[str] = []
    for line in stdout.strip().splitlines():
        m = pattern.search(line)
        if m:
            branches.append(m.group(1))
    return sorted(branches)


def _sanitize_name(git_url: str) -> str:
    """从 Git URL 提取目录名"""
    name = git_url.rstrip("/").split("/")[-1]
    if name.endswith(".git"):
        name = name[:-4]
    # 仅保留安全字符
    name = re.sub(r"[^\w.\-+]", "_", name)
    return name or "repo"


def clone_repo(git_url: str, branch: str, username: str = "") -> dict:
    """克隆远程仓库到 projects_root/{username} 下"""
    root = get_projects_root()
    if username:
        root = root / username
    root.mkdir(parents=True, exist_ok=True)
    dest_name = _sanitize_name(git_url)
    dest = root / dest_name

    def _run(cmd: list[str], cwd=None, timeout=120):
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, check=False, env=_ENV, timeout=timeout)
        if r.returncode != 0:
            stderr = _decode(r.stderr).lower()
            if "authentication failed" in stderr or "could not read username" in stderr:
                raise RuntimeError(
                    "远程仓库需要认证，请确认已配置 SSH Key 或使用公开仓库地址。"
                    " SSH 仓库格式: git@github.com:user/repo.git"
                )
            raise RuntimeError(_decode(r.stderr) or _decode(r.stdout) or "未知错误")
        return r

    if dest.exists():
        _run(["git", "fetch", "origin", "--prune"], cwd=dest, timeout=120)
        _run(["git", "checkout", branch], cwd=dest, timeout=30)
        _run(["git", "pull", "origin", branch], cwd=dest, timeout=120)
    else:
        _run(["git", "clone", "--single-branch", "--branch", branch, "--depth", "50", git_url, str(dest)], timeout=300)

    return {
        "name": dest_name,
        "path": str(dest.resolve()),
    }


def get_commits(
    project_path: str,
    limit: int = 50,
    branch: str = "",
    since: str = "",
    until: str = "",
) -> list[dict]:
    """获取 Git 仓库 commit 记录（可选按分支/时间过滤）

    since / until 格式: YYYY-MM-DD
    """
    repo = Path(project_path)
    if not (repo / ".git").exists():
        raise FileNotFoundError(f"不是 Git 仓库: {project_path}")

    args = [
        "git",
        "-c", "core.quotepath=false",
        "-c", "i18n.logOutputEncoding=utf-8",
        "log",
        f"--max-count={limit}",
        "--format=%H|%h|%s|%an|%ad",
        "--date=short",
    ]
    if since:
        args.append(f"--since={since}")
    if until:
        args.append(f"--until={until}")
    if branch:
        args.append(branch)

    result = subprocess.run(
        args,
        cwd=repo,
        capture_output=True,
        check=False,
        env=_ENV,
    )

    stdout = _decode(result.stdout)
    if result.returncode != 0:
        stderr = _decode(result.stderr)
        raise RuntimeError(f"git log 失败: {stderr or stdout}")

    commits = []
    for line in stdout.strip().splitlines():
        parts = line.split("|", 4)
        if len(parts) >= 5:
            commits.append({
                "hash": parts[0],
                "short_hash": parts[1],
                "message": parts[2],
                "author": parts[3],
                "date": parts[4],
            })
    return commits


def _decode(data: bytes | None) -> str:
    if not data:
        return ""
    for encoding in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
