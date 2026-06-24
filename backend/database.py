"""数据库 —— 通过环境变量 / config.json 配置，支持 MySQL / SQLite 自动切换

优先级: .env 环境变量 > config.json > 默认 SQLite
"""

import json
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "data"
DB_PATH = DB_DIR / "app.db"

Base = declarative_base()

# 全局变量，启动时由 init_db() 初始化
engine = None
SessionLocal = None


def _read_env_db_config() -> dict:
    """从环境变量读取数据库配置"""
    host = os.getenv("DB_HOST", "").strip()
    if host:
        return {
            "host": host,
            "port": int(os.getenv("DB_PORT", "3306")),
            "user": os.getenv("DB_USER", "root").strip(),
            "password": os.getenv("DB_PASSWORD", ""),
            "db_name": os.getenv("DB_NAME", "git_diff_util").strip(),
        }
    return {}


def _read_json_db_config() -> dict:
    """从 config.json 读取数据库配置（回退方案）"""
    config_file = ROOT / "config.json"
    if config_file.exists():
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            db_cfg = data.get("database")
            if isinstance(db_cfg, dict):
                return db_cfg
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _get_mysql_url(db_cfg: dict) -> str | None:
    """从配置字典构建 MySQL 连接 URL，关键字段缺失则返回 None"""
    host = (db_cfg.get("host") or "").strip()
    port = db_cfg.get("port", 3306)
    user = (db_cfg.get("user") or "").strip()
    password = db_cfg.get("password", "")
    db_name = (db_cfg.get("db_name") or "").strip()
    if not all([host, user, db_name]):
        return None
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_name}?charset=utf8mb4"


def get_database_url() -> str | None:
    """读取配置并返回数据库 URL: 环境变量 > config.json > None(SQLite)"""
    db_cfg = _read_env_db_config()
    if not db_cfg:
        db_cfg = _read_json_db_config()
    return _get_mysql_url(db_cfg)


def get_database_config() -> dict | None:
    """获取当前生效的数据库配置（不含密码时可用于日志）"""
    db_cfg = _read_env_db_config()
    if not db_cfg:
        db_cfg = _read_json_db_config()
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


def init_db() -> None:
    """初始化数据库引擎与 Session 工厂，自动建表"""
    global engine, SessionLocal

    db_url = get_database_url()

    if db_url:
        engine = create_engine(
            db_url,
            echo=False,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
            pool_recycle=3600,
        )
    else:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            f"sqlite:///{DB_PATH}",
            connect_args={"check_same_thread": False},
            echo=False,
            pool_pre_ping=True,
        )

    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    # 延迟导入，确保 models 模块已注册
    import backend.models.db_models  # noqa: F401
    Base.metadata.create_all(bind=engine)


def get_session():
    """便捷获取 session（用完记得 close）"""
    if SessionLocal is None:
        raise RuntimeError("数据库未初始化，请先调用 init_db()")
    return SessionLocal()


def get_engine_type() -> str:
    """返回当前数据库引擎类型: 'mysql' | 'sqlite'"""
    return "mysql" if get_database_url() else "sqlite"
