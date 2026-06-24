"""动态配置管理：优先 DB，回退 JSON 文件

说明：
- 数据库连接配置（database）只存在于 config.json，不会写入 DB
- 应用配置（projects_root 等）同时存储在 DB 和 JSON 中
"""

import json
import os
from pathlib import Path
from typing import Any

from backend.database import get_session
from backend.models.db_models import DbConfig

CONFIG_FILE = Path(__file__).resolve().parent.parent.parent / "config.json"

# 属于数据库连接配置的 key，不应写入 DB config 表
_DB_CONNECT_KEYS = {"database"}


def _defaults() -> dict[str, Any]:
    return {
        "projects_root": os.getenv("GIT_PROJECTS_ROOT", str(Path.home() / "projects")),
    }


def _load_json() -> dict[str, Any]:
    """读取 JSON 配置文件（回退方案）"""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            defaults = _defaults()
            for k, v in defaults.items():
                if k not in data:
                    data[k] = v
            return data
        except (json.JSONDecodeError, OSError):
            pass
    return _defaults()


def _load_from_db() -> dict[str, Any] | None:
    """从数据库加载配置"""
    session = get_session()
    try:
        rows = session.query(DbConfig).all()
        if not rows:
            return None
        data: dict[str, Any] = {}
        for row in rows:
            v = row.value
            try:
                v = json.loads(row.value)
            except (json.JSONDecodeError, TypeError):
                pass
            data[row.key] = v
        return data
    except Exception:
        return None
    finally:
        session.close()


def _save_to_db(data: dict[str, Any]) -> None:
    """保存应用配置到数据库（自动排除 database 连接配置）"""
    session = get_session()
    try:
        for key, value in data.items():
            if key in _DB_CONNECT_KEYS:
                continue
            row = session.get(DbConfig, key)
            str_val = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
            if row:
                row.value = str_val
            else:
                session.add(DbConfig(key=key, value=str_val))
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _load() -> dict[str, Any]:
    """读取配置（优先 DB → JSON 回退 → 默认值）"""
    db_data = _load_from_db()
    if db_data:
        defaults = _defaults()
        for k, v in defaults.items():
            if k not in db_data:
                db_data[k] = v
        return db_data

    json_data = _load_json()
    # 过滤掉数据库连接配置
    return {k: v for k, v in json_data.items() if k not in _DB_CONNECT_KEYS}


def get_database_config() -> dict[str, Any] | None:
    """读取 MySQL 数据库配置: 环境变量 > config.json，避免循环依赖"""
    # 1. 优先环境变量
    host = os.getenv("DB_HOST", "").strip()
    if host:
        return {
            "host": host,
            "port": int(os.getenv("DB_PORT", "3306")),
            "user": os.getenv("DB_USER", "root").strip(),
            "password": os.getenv("DB_PASSWORD", ""),
            "db_name": os.getenv("DB_NAME", "git_diff_util").strip(),
        }

    # 2. 回退 config.json
    if not CONFIG_FILE.exists():
        return None
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None

    db_cfg = cfg.get("database")
    if not db_cfg or not isinstance(db_cfg, dict):
        return None
    host = (db_cfg.get("host") or "").strip()
    user = (db_cfg.get("user") or "").strip()
    db_name = (db_cfg.get("db_name") or "").strip()
    if host and user and db_name:
        return {
            "host": host,
            "port": db_cfg.get("port", 3306),
            "user": user,
            "password": db_cfg.get("password", ""),
            "db_name": db_name,
        }
    return None


def get_projects_root() -> Path:
    data = _load()
    root = data.get("projects_root", "")
    if root:
        p = Path(root).expanduser().resolve()
        return p
    return Path.home() / "projects"


def get_all_config() -> dict[str, Any]:
    return _load()


def update_config(updates: dict[str, Any]) -> dict[str, Any]:
    data = _load()
    for k, v in updates.items():
        if k == "projects_root":
            data[k] = str(v)
        else:
            data[k] = v
    # 同时写 DB 和 JSON（兼容性）
    _save_to_db(data)
    _save_json(data)
    return data


def _save_json(data: dict[str, Any]) -> None:
    """持久化到 JSON 文件（保留原文件中的 database 配置不丢失）"""
    # 读取原文件中的 database 配置（如果存在）
    existing_db_cfg = None
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                existing = json.load(f)
            existing_db_cfg = existing.get("database")
        except (json.JSONDecodeError, OSError):
            pass

    # 合并：应用配置 + 保留的 database 配置
    output = {k: v for k, v in data.items() if k not in _DB_CONNECT_KEYS}
    if existing_db_cfg:
        output["database"] = existing_db_cfg

    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


def migrate_json_to_db() -> None:
    """一次性：将 JSON 配置迁移到 DB（如果 DB 为空）；database 连接配置不入库"""
    db_data = _load_from_db()
    if db_data:
        return
    json_data = _load_json()
    _save_to_db(json_data)
