"""任务管理服务：创建 / 查询 / 执行 / WebSocket 通知（DB 持久化 + 内存缓存）"""

import asyncio
import threading
from datetime import datetime, timezone

from sqlalchemy import desc

from backend.database import get_session
from backend.models.task import OutputFormat, Task, TaskStatus
from backend.models.db_models import Dbtask
from backend.services.analysis_runner import AnalysisRunner, get_progress_callback
from backend.services.cancel_manager import set_cancelled, clear_cancelled, is_cancelled

# 内存缓存（热数据）：任务 ID → Task dataclass，保障 WebSocket 通知性能
_tasks: dict[str, Task] = {}
_lock = threading.Lock()
_subscribers: dict[str, list[asyncio.Queue]] = {}


def _persist(task: Task) -> None:
    """将 Task 写入数据库（insert or update）"""
    session = get_session()
    try:
        existing = session.get(Dbtask, task.id)
        if existing:
            # 更新已有行
            for col, val in Dbtask.from_task(task).__dict__.items():
                if not col.startswith("_") and col != "id":
                    setattr(existing, col, val)
        else:
            session.add(Dbtask.from_task(task))
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _load_from_db(task_id: str) -> Task | None:
    """从数据库加载单个任务"""
    session = get_session()
    try:
        row = session.get(Dbtask, task_id)
        return row.to_task() if row else None
    finally:
        session.close()


def create_task(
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
) -> Task:
    task = Task.create(
        user_id=user_id,
        username=username,
        base_ref=base_ref,
        head_ref=head_ref,
        repo_path=repo_path,
        project_name=project_name,
        diff_mode=diff_mode,
        output_format=output_format,
        max_chunks=max_chunks,
        workers=workers,
    )
    # 持久化到 DB + 写入内存缓存
    _persist(task)
    with _lock:
        _tasks[task.id] = task
    return task


def get_task(task_id: str) -> Task | None:
    """读取任务（优先内存缓存，回退 DB）"""
    with _lock:
        if task_id in _tasks:
            return _tasks[task_id]
    # 缓存缺失 → 从 DB 加载并回填缓存
    task = _load_from_db(task_id)
    if task and task.status not in (TaskStatus.DONE, TaskStatus.FAILED):
        with _lock:
            _tasks[task_id] = task
    return task


def list_tasks(user_id: str = "", limit: int = 100, offset: int = 0) -> list[Task]:
    """列出任务（从 DB 查询，支持分页）"""
    session = get_session()
    try:
        q = session.query(Dbtask).order_by(desc(Dbtask.created_at))
        if user_id:
            q = q.filter(Dbtask.user_id == user_id)
        return [row.to_task() for row in q.offset(offset).limit(limit).all()]
    finally:
        session.close()


def is_cancelled(task_id: str) -> bool:
    """检查任务是否已被取消"""
    with _lock:
        return _cancel_flags.get(task_id, False)


def cancel_task(task_id: str) -> Task:
    """取消正在运行的任务"""
    task = get_task(task_id)
    if not task:
        raise ValueError(f"任务不存在: {task_id}")
    if task.status in (TaskStatus.DONE, TaskStatus.FAILED, TaskStatus.CANCELLED):
        raise ValueError(f"任务已终止，无法取消，当前状态: {task.status.value}")

    set_cancelled(task_id)
    with _lock:
        task.status = TaskStatus.CANCELLED
        task.current_step = "用户已取消"
        task.updated_at = datetime.now(timezone.utc).isoformat()
        _tasks[task.id] = task

    _persist(task)
    return task


def count_tasks(user_id: str = "") -> int:
    """统计任务总数"""
    session = get_session()
    try:
        q = session.query(Dbtask)
        if user_id:
            q = q.filter(Dbtask.user_id == user_id)
        return q.count()
    finally:
        session.close()


async def _notify_subscribers(task_id: str, data: dict) -> None:
    if task_id in _subscribers:
        dead: list[asyncio.Queue] = []
        for q in _subscribers[task_id]:
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            _subscribers[task_id].remove(q)
        if not _subscribers[task_id]:
            del _subscribers[task_id]


async def _on_progress(task_id: str, **kwargs) -> None:
    task = get_task(task_id)
    if not task:
        return
    with _lock:
        for key, value in kwargs.items():
            if hasattr(task, key):
                if key == "status" and isinstance(value, str):
                    value = TaskStatus(value)
                setattr(task, key, value)
        task.updated_at = datetime.now(timezone.utc).isoformat()
    # 同步写 DB
    _persist(task)
    await _notify_subscribers(task_id, task.to_dict())


async def subscribe(task_id: str) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=256)
    if task_id not in _subscribers:
        _subscribers[task_id] = []
    _subscribers[task_id].append(q)
    return q


def unsubscribe(task_id: str, q: asyncio.Queue) -> None:
    if task_id in _subscribers:
        try:
            _subscribers[task_id].remove(q)
        except ValueError:
            pass
        if not _subscribers[task_id]:
            _subscribers.pop(task_id, None)


def run_analysis(task_id: str) -> None:
    task = get_task(task_id)
    if not task:
        return

    # 清除之前的取消标志
    clear_cancelled(task_id)

    cb = get_progress_callback()
    cb.add_handler(_on_progress)

    def _run():
        runner = AnalysisRunner(task_id, cb)
        try:
            if task.output_format == OutputFormat.CSV:
                runner.run_csv(
                    base_ref=task.base_ref,
                    head_ref=task.head_ref,
                    repo_path=task.repo_path,
                    diff_mode=task.diff_mode,
                    max_chunks=task.max_chunks,
                    workers=task.workers,
                )
            else:
                runner.run(
                    base_ref=task.base_ref,
                    head_ref=task.head_ref,
                    repo_path=task.repo_path,
                    diff_mode=task.diff_mode,
                    max_chunks=task.max_chunks,
                    workers=task.workers,
                )
        except Exception as e:
            task_obj = get_task(task_id)
            if task_obj:
                with _lock:
                    # 如果已取消则不覆盖为失败
                    if task_obj.status != TaskStatus.CANCELLED:
                        task_obj.status = TaskStatus.FAILED
                        task_obj.error = str(e)
                        task_obj.current_step = f"失败: {e}"
                        task_obj.updated_at = datetime.now(timezone.utc).isoformat()
                _persist(task_obj)

    threading.Thread(target=_run, daemon=True).start()

    # ── 启动后从内存缓存中清理已完成/失败的历史任务 ──
    _prune_cache()


def _prune_cache() -> None:
    """清理内存缓存中已终止的任务（保留 1 小时内完成的）"""
    import time as _time
    now_ts = _time.time()
    with _lock:
        stale = []
        for tid, t in _tasks.items():
            if t.status in (TaskStatus.DONE, TaskStatus.FAILED, TaskStatus.CANCELLED):
                try:
                    created_dt = datetime.fromisoformat(t.created_at)
                    age_sec = now_ts - created_dt.timestamp()
                    if age_sec > 3600:
                        stale.append(tid)
                except (ValueError, OSError):
                    pass
        for tid in stale:
            del _tasks[tid]
            clear_cancelled(tid)


def retry_task(task_id: str) -> Task:
    """重试失败/已取消/已完成的任务：重置状态并重新运行分析"""
    task = get_task(task_id)
    if not task:
        raise ValueError(f"任务不存在: {task_id}")
    if task.status not in (TaskStatus.FAILED, TaskStatus.DONE, TaskStatus.CANCELLED):
        raise ValueError(f"只有失败、已取消或已完成的任务才能重试，当前状态: {task.status.value}")

    # 清除取消标志
    clear_cancelled(task_id)

    # 重置任务状态
    with _lock:
        task.status = TaskStatus.PENDING
        task.progress = 0.0
        task.chunks_total = 0
        task.chunks_done = 0
        task.current_step = "等待重试"
        task.error = None
        task.report = None
        task.diff_summary = ""
        task.updated_at = datetime.now(timezone.utc).isoformat()
        _tasks[task.id] = task  # 回填缓存

    _persist(task)
    run_analysis(task.id)
    return task
