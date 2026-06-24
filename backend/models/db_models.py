"""SQLAlchemy ORM 模型 —— 对应数据库表"""

from sqlalchemy import Column, String, Integer, Float, Text

from backend.database import Base
from backend.models.task import Task, TaskStatus, OutputFormat


# ── 用户表 ──────────────────────────────────────────

class DbUser(Base):
    __tablename__ = "users"

    id = Column(String(32), primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    is_admin = Column(Integer, default=0)
    created_at = Column(String(32), nullable=False)


# ── 任务表 ──────────────────────────────────────────

class Dbtask(Base):
    __tablename__ = "tasks"

    id = Column(String(32), primary_key=True, index=True)
    user_id = Column(String(32), index=True, nullable=False)
    username = Column(String(64), nullable=False)
    base_ref = Column(String(64), nullable=False)
    head_ref = Column(String(64), nullable=False)
    repo_path = Column(Text, nullable=False)
    project_name = Column(String(256), default="")
    diff_mode = Column(String(16), default="two-dot")
    output_format = Column(String(8), default="md")
    max_chunks = Column(Integer, default=0)
    workers = Column(Integer, default=3)
    status = Column(String(16), default="pending", index=True)
    progress = Column(Float, default=0.0)
    chunks_total = Column(Integer, default=0)
    chunks_done = Column(Integer, default=0)
    current_step = Column(String(256), default="等待开始")
    diff_summary = Column(Text, default="")
    report = Column(Text, nullable=True)
    csv_data = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(String(32), nullable=False)
    updated_at = Column(String(32), nullable=False)

    def to_task(self) -> Task:
        """ORM 对象 → 业务 dataclass"""
        return Task(
            id=self.id,
            user_id=self.user_id,
            username=self.username,
            base_ref=self.base_ref,
            head_ref=self.head_ref,
            repo_path=self.repo_path,
            project_name=self.project_name or "",
            diff_mode=self.diff_mode,
            output_format=OutputFormat(self.output_format),
            max_chunks=self.max_chunks or 0,
            workers=self.workers or 3,
            status=TaskStatus(self.status),
            progress=self.progress or 0.0,
            chunks_total=self.chunks_total or 0,
            chunks_done=self.chunks_done or 0,
            current_step=self.current_step or "",
            diff_summary=self.diff_summary or "",
            report=self.report,
            csv_data=self.csv_data,
            error=self.error,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )

    @staticmethod
    def from_task(task: Task) -> "Dbtask":
        """业务 dataclass → ORM 对象"""
        return Dbtask(
            id=task.id,
            user_id=task.user_id,
            username=task.username,
            base_ref=task.base_ref,
            head_ref=task.head_ref,
            repo_path=task.repo_path,
            project_name=task.project_name,
            diff_mode=task.diff_mode,
            output_format=task.output_format.value,
            max_chunks=task.max_chunks,
            workers=task.workers,
            status=task.status.value,
            progress=task.progress,
            chunks_total=task.chunks_total,
            chunks_done=task.chunks_done,
            current_step=task.current_step,
            diff_summary=task.diff_summary,
            report=task.report,
            csv_data=task.csv_data,
            error=task.error,
            created_at=task.created_at,
            updated_at=task.updated_at,
        )


# ── 配置表（KV）──────────────────────────────────────

class DbConfig(Base):
    __tablename__ = "config"

    key = Column(String(64), primary_key=True)
    value = Column(Text, default="")
