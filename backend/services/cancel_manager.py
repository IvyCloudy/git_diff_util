"""取消标志管理器 —— 独立模块，避免循环导入"""

import threading

# 任务取消标志：task_id → bool
_cancel_flags: dict[str, bool] = {}
_lock = threading.Lock()


def set_cancelled(task_id: str) -> None:
    """标记任务为已取消"""
    with _lock:
        _cancel_flags[task_id] = True


def clear_cancelled(task_id: str) -> None:
    """清除取消标志"""
    with _lock:
        _cancel_flags.pop(task_id, None)


def is_cancelled(task_id: str) -> bool:
    """检查任务是否已被取消"""
    with _lock:
        return _cancel_flags.get(task_id, False)
