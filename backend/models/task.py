"""Task 数据模型"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class TaskStatus(str, Enum):
    PENDING = "pending"
    COLLECTING = "collecting"
    ANALYZING = "analyzing"
    MERGING = "merging"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class OutputFormat(str, Enum):
    MARKDOWN = "md"
    CSV = "csv"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Task:
    id: str
    user_id: str               # 用户标识（哈希）
    username: str               # 用户名
    base_ref: str
    head_ref: str
    repo_path: str
    project_name: str           # 项目名（用于显示）
    diff_mode: str
    output_format: OutputFormat
    max_chunks: int
    workers: int
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0
    chunks_total: int = 0
    chunks_done: int = 0
    current_step: str = "等待开始"
    diff_summary: str = ""
    report: str | None = None       # Markdown 报告 或 CSV 内容
    csv_data: str | None = None     # CSV 原始数据（format=csv 时）
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def to_dict(self, include_full_report: bool = True) -> dict:
        d = {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.username,
            "base_ref": self.base_ref,
            "head_ref": self.head_ref,
            "repo_path": self.repo_path,
            "project_name": self.project_name,
            "diff_mode": self.diff_mode,
            "output_format": self.output_format.value,
            "max_chunks": self.max_chunks,
            "workers": self.workers,
            "status": self.status.value,
            "progress": round(self.progress, 1),
            "chunks_total": self.chunks_total,
            "chunks_done": self.chunks_done,
            "current_step": self.current_step,
            "diff_summary": self.diff_summary,
            "report": self.report if include_full_report else None,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        return d

    @staticmethod
    def create(
        user_id: str,
        username: str,
        base_ref: str,
        head_ref: str,
        repo_path: str,
        project_name: str = "",
        diff_mode: str = "two-dot",
        output_format: OutputFormat = OutputFormat.MARKDOWN,
        max_chunks: int = 0,
        workers: int = 3,
    ) -> "Task":
        return Task(
            id=uuid.uuid4().hex[:12],
            user_id=user_id,
            username=username,
            base_ref=base_ref,
            head_ref=head_ref,
            repo_path=repo_path,
            project_name=project_name,
            diff_mode=diff_mode,
            output_format=output_format,
            max_chunks=max_chunks or 0,
            workers=workers or 3,
        )
