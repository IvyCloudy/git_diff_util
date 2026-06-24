#!/usr/bin/env python3
"""MySQL 数据库迁移脚本 —— 创建库、表、初始数据

配置优先级: .env 环境变量 > config.json

用法:
    python3 scripts/mysql_migrate.py              # 使用 .env 或 config.json 中的数据库配置
    python3 scripts/mysql_migrate.py --dry-run    # 仅打印 SQL，不执行

前置条件:
    - .env 中配置了 DB_HOST/DB_USER/DB_NAME 或 config.json 中有 database 块
    - MySQL 服务已运行
    - pip install pymysql passlib[bcrypt]
"""

import json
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

# ── 读取配置: 环境变量 > config.json ──
host = os.getenv("DB_HOST", "").strip()
if host:
    port = int(os.getenv("DB_PORT", "3306"))
    user = os.getenv("DB_USER", "").strip()
    password = os.getenv("DB_PASSWORD", "")
    db_name = os.getenv("DB_NAME", "").strip()
else:
    config_file = ROOT / "config.json"
    if not config_file.exists():
        print("[ERROR] 未找到 .env 或 config.json，请先配置数据库连接信息")
        print("  .env 方式: 设置 DB_HOST / DB_USER / DB_NAME 环境变量")
        print("  JSON方式: config.json 中配置 database 块")
        sys.exit(1)
    with open(config_file, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    db = cfg.get("database")
    if not db or not isinstance(db, dict):
        print("[ERROR] .env 无 DB_HOST 且 config.json 中未配置 database 块")
        sys.exit(1)
    host = (db.get("host") or "").strip()
    port = db.get("port", 3306)
    user = (db.get("user") or "").strip()
    password = db.get("password", "")
    db_name = (db.get("db_name") or "").strip()

if not all([host, user, db_name]):
    print("[ERROR] 数据库配置不完整，需要 host / user / db_name")
    sys.exit(1)

dry_run = "--dry-run" in sys.argv

# ── SQL 定义 ──
CREATE_DATABASE = f"CREATE DATABASE IF NOT EXISTS `{db_name}` DEFAULT CHARACTER SET utf8mb4 DEFAULT COLLATE utf8mb4_unicode_ci;"

USE_DB = f"USE `{db_name}`;"

CREATE_USERS = """CREATE TABLE IF NOT EXISTS `users` (
    `id`          VARCHAR(32)  NOT NULL,
    `username`    VARCHAR(64)  NOT NULL,
    `password_hash` VARCHAR(256) NOT NULL,
    `is_admin`    INT          DEFAULT 0,
    `created_at`  VARCHAR(32)  NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE INDEX `ix_users_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"""

CREATE_TASKS = """CREATE TABLE IF NOT EXISTS `tasks` (
    `id`             VARCHAR(32)  NOT NULL,
    `user_id`        VARCHAR(32)  NOT NULL,
    `username`       VARCHAR(64)  NOT NULL,
    `base_ref`       VARCHAR(64)  NOT NULL,
    `head_ref`       VARCHAR(64)  NOT NULL,
    `repo_path`      TEXT         NOT NULL,
    `project_name`   VARCHAR(256) DEFAULT '',
    `diff_mode`      VARCHAR(16)  DEFAULT 'two-dot',
    `output_format`  VARCHAR(8)   DEFAULT 'md',
    `max_chunks`     INT          DEFAULT 0,
    `workers`        INT          DEFAULT 3,
    `status`         VARCHAR(16)  DEFAULT 'pending',
    `progress`       FLOAT        DEFAULT 0.0,
    `chunks_total`   INT          DEFAULT 0,
    `chunks_done`    INT          DEFAULT 0,
    `current_step`   VARCHAR(256) DEFAULT '等待开始',
    `diff_summary`   TEXT         DEFAULT '',
    `report`         TEXT         NULL,
    `csv_data`       TEXT         NULL,
    `error`          TEXT         NULL,
    `created_at`     VARCHAR(32)  NOT NULL,
    `updated_at`     VARCHAR(32)  NOT NULL,
    PRIMARY KEY (`id`),
    INDEX `ix_tasks_user_id` (`user_id`),
    INDEX `ix_tasks_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"""

CREATE_CONFIG = """CREATE TABLE IF NOT EXISTS `config` (
    `key`   VARCHAR(64) NOT NULL,
    `value` TEXT        DEFAULT '',
    PRIMARY KEY (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"""

ADMIN_HASH = (
    "$2b$12$LJ3m4ys3K8O0a3zE1ZyVUOq5Xk1fZf6X1Xk1fZf6X1Xk1fZf6X"  # placeholder
)

if dry_run:
    print("=== DRY RUN (仅打印 SQL) ===")
    print(f"-- 目标: {user}@{host}:{port}/{db_name}")
    print("-- 先连接 MySQL (无指定库) 执行:")
    print(CREATE_DATABASE)
    print(USE_DB)
    print(CREATE_USERS)
    print(CREATE_TASKS)
    print(CREATE_CONFIG)
    print("-- 管理员用户由首次启动时 seed_admin_user() 自动创建")
    print("=== DRY RUN 结束 ===")
    sys.exit(0)

# ── 执行迁移 ──
try:
    import pymysql
except ImportError:
    print("[ERROR] 缺少 pymysql，请运行: pip install pymysql")
    sys.exit(1)

# 先连接 MySQL（不指定数据库）创建库
print(f"[INFO] 连接 MySQL ({user}@{host}:{port}) 创建数据库...")
try:
    conn = pymysql.connect(host=host, port=port, user=user, password=password)
    with conn.cursor() as cur:
        cur.execute(CREATE_DATABASE)
        print(f"  ✓ 数据库 {db_name} 已创建/确认")
    conn.close()
except pymysql.Error as e:
    print(f"[ERROR] 创建数据库失败: {e}")
    sys.exit(1)

# 连接指定数据库创建表
print(f"[INFO] 连接 {db_name} 创建表...")
try:
    conn = pymysql.connect(
        host=host, port=port, user=user, password=password, database=db_name
    )
    with conn.cursor() as cur:
        for name, sql in [
            ("users", CREATE_USERS),
            ("tasks", CREATE_TASKS),
            ("config", CREATE_CONFIG),
        ]:
            cur.execute(sql)
            print(f"  ✓ 表 {name} 已创建/确认")
    conn.commit()
    conn.close()
except pymysql.Error as e:
    print(f"[ERROR] 创建表失败: {e}")
    sys.exit(1)

# ── 种子管理员用户 ──
print("[INFO] 写入管理员用户...")
try:
    from passlib.context import CryptContext
    import uuid
    import datetime

    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    # 从 .env 读取 admin 密码，默认 admin123
    try:
        from dotenv import load_dotenv
        import os
        load_dotenv(ROOT / ".env")
        auth_users = os.getenv("AUTH_USERS", "admin:admin123")
        admin_pwd = "admin123"
        for pair in auth_users.split(","):
            name, pwd = pair.strip().split(":", 1)
            if name.strip() == "admin":
                admin_pwd = pwd.strip()
                break
    except Exception:
        admin_pwd = "admin123"

    admin_hash = pwd_context.hash(admin_pwd)
    user_id = uuid.uuid4().hex[:12]
    created_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    conn = pymysql.connect(
        host=host, port=port, user=user, password=password, database=db_name
    )
    with conn.cursor() as cur:
        cur.execute(
            "INSERT IGNORE INTO users (id, username, password_hash, is_admin, created_at) "
            "VALUES (%s, %s, %s, %s, %s)",
            (user_id, "admin", admin_hash, 1, created_at),
        )
        if cur.rowcount > 0:
            print(f"  ✓ 管理员用户 admin 已创建")
        else:
            print(f"  ⓘ 管理员用户已存在，跳过")
    conn.commit()
    conn.close()
except Exception as e:
    print(f"[WARN] 管理员用户种子失败（可忽略，首次启动会自动补充）: {e}")

print("\n[SUCCESS] MySQL 数据库迁移完成 ✓")
print(f"  连接信息: {user}@{host}:{port}/{db_name}")
print(f"  管理员账号: admin / (密码见 .env AUTH_USERS 或默认 admin123)")
