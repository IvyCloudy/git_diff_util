"""断点续传：将分析进度持久化到 output/.checkpoints/"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from git_test_points.git import DEFAULT_DIFF_MODE, resolve_ref, run_git


CHECKPOINT_VERSION = 2
DEFAULT_CHECKPOINT_DIR = Path("output/.checkpoints")


def diff_fingerprint(
    repo_path: Path,
    base_ref: str,
    head_ref: str,
    diff_mode: str = DEFAULT_DIFF_MODE,
) -> str:
    """引用解析后的 commit + 变更文件 → 稳定指纹。"""
    from git_test_points.git import diff_range

    repo_path = repo_path.resolve()
    rev_base = run_git(["rev-parse", base_ref], repo_path).strip()
    rev_head = run_git(["rev-parse", head_ref], repo_path).strip()
    range_spec = diff_range(base_ref, head_ref, diff_mode)
    names = run_git(["diff", "--name-only", range_spec], repo_path)
    files = ",".join(sorted(names.splitlines())) if names else ""
    raw = f"{rev_base}|{rev_head}|{diff_mode}|{files}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def checkpoint_key(
    repo_path: str,
    base_ref: str,
    head_ref: str,
    diff_mode: str = DEFAULT_DIFF_MODE,
) -> str:
    repo = Path(repo_path).resolve()
    slug = hashlib.sha256(str(repo).encode()).hexdigest()[:8]
    try:
        base_short = resolve_ref(repo, base_ref, short=8)
        head_short = resolve_ref(repo, head_ref, short=8)
    except RuntimeError:
        base_short = base_ref.replace("/", "_")[:16]
        head_short = head_ref.replace("/", "_")[:16]
    mode = diff_mode.replace("-", "")
    return f"{slug}_{base_short}_{head_short}_{mode}"


class CheckpointStore:
    def __init__(self, directory: Path | str = DEFAULT_CHECKPOINT_DIR):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._path: Path | None = None

    def path_for(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def bind(self, key: str) -> None:
        self._path = self.path_for(key)

    def load(self) -> dict[str, Any] | None:
        if not self._path or not self._path.exists():
            return None
        data = json.loads(self._path.read_text(encoding="utf-8"))
        if data.get("version") not in (1, CHECKPOINT_VERSION):
            return None
        return data

    def save(self, data: dict[str, Any]) -> None:
        if not self._path:
            return
        data = {
            **data,
            "version": CHECKPOINT_VERSION,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def clear(self) -> None:
        if self._path and self._path.exists():
            self._path.unlink()
