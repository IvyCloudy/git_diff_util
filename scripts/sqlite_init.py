#!/usr/bin/env python3
"""SQLite 初始化脚本 —— 创建数据库、表、管理员用户

用法:
    python3 scripts/sqlite_init.py              # 初始化 SQLite 数据库
    python3 scripts/sqlite_init.py --dry-run    # 仅预览操作，不执行

说明:
    - 数据库文件位于 data/app.db
    - 表结构与 MySQL 一致（users / tasks / config）
    - 安全可重复执行（表已存在则跳过，管理员已存在则跳过）
    - 密码从 .env AUTH_USERS 读取，默认 admin:admin123
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# ── 加载 .env ──
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

dry_run = "--dry-run" in sys.argv

db_path = ROOT / "data" / "app.db"

if dry_run:
    print("=== DRY RUN (仅预览) ===")
    print(f"[INFO] 数据库文件: {db_path}")
    print(f"[INFO] 引擎类型: SQLite")
    print()
    print("将执行以下操作:")
    print(f"  1. 创建目录 data/")
    print(f"  2. 创建表: users, tasks, config")
    print(f"  3. 种子管理员用户 admin（密码来自 .env AUTH_USERS，默认 admin123）")
    print()
    print("=== DRY RUN 结束 ===")
    sys.exit(0)

# ── 初始化数据库 ──
print(f"[INFO] 数据库文件: {db_path}")

# 确保 data 目录存在
(ROOT / "data").mkdir(parents=True, exist_ok=True)
print(f"  ✓ 目录 data/ 已确认")

from backend.database import init_db, get_engine_type

init_db()

print(f"  ✓ 引擎类型: {get_engine_type()}")
print(f"  ✓ 数据库文件: {db_path.resolve()}")

# ── 种子管理员用户 ──
print("[INFO] 写入管理员用户...")
from backend.auth import seed_admin_user

try:
    seed_admin_user()
    print(f"  ✓ 管理员用户处理完成（已存在则跳过）")
except Exception as e:
    print(f"[WARN] 管理员用户种子失败（可忽略，首次启动会自动补充）: {e}")

# ── 验证 ──
from backend.database import get_session
from backend.models.db_models import DbUser, Dbtask, DbConfig

session = get_session()
try:
    user_count = session.query(DbUser).count()
    table_count = len(
        session.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    )
    print()
    print(f"[SUCCESS] SQLite 数据库初始化完成 ✓")
    print(f"  表数量: {table_count}")
    print(f"  用户数: {user_count}")
    print(f"  管理员账号: admin / (密码见 .env AUTH_USERS 或默认 admin123)")
finally:
    session.close()
