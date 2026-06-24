"""用户管理服务：CRUD 操作"""

import uuid
from datetime import datetime, timezone

from backend.auth import hash_password
from backend.database import get_session
from backend.models.db_models import DbUser


def list_users() -> list[dict]:
    """列出所有用户"""
    session = get_session()
    try:
        rows = session.query(DbUser).order_by(DbUser.created_at).all()
        return [
            {
                "id": r.id,
                "username": r.username,
                "is_admin": bool(r.is_admin),
                "created_at": r.created_at,
            }
            for r in rows
        ]
    finally:
        session.close()


def create_user(username: str, password: str, is_admin: bool = False) -> dict:
    """创建新用户"""
    session = get_session()
    try:
        existing = session.query(DbUser).filter(DbUser.username == username).first()
        if existing:
            raise ValueError(f"用户名已存在: {username}")

        now = datetime.now(timezone.utc).isoformat()
        row = DbUser(
            id=uuid.uuid4().hex[:12],
            username=username,
            password_hash=hash_password(password),
            is_admin=1 if is_admin else 0,
            created_at=now,
        )
        session.add(row)
        session.commit()
        return {
            "id": row.id,
            "username": row.username,
            "is_admin": bool(row.is_admin),
            "created_at": row.created_at,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def update_user(user_id: str, password: str = "", is_admin: bool = False) -> dict:
    """修改用户密码 / 管理员标识"""
    session = get_session()
    try:
        row = session.query(DbUser).filter(DbUser.id == user_id).first()
        if not row:
            raise ValueError(f"用户不存在: {user_id}")

        if password:
            row.password_hash = hash_password(password)
        if is_admin is not None:
            row.is_admin = 1 if is_admin else 0

        session.commit()
        return {
            "id": row.id,
            "username": row.username,
            "is_admin": bool(row.is_admin),
            "created_at": row.created_at,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def delete_user(user_id: str) -> None:
    """删除用户（禁止删除自己）"""
    session = get_session()
    try:
        row = session.query(DbUser).filter(DbUser.id == user_id).first()
        if not row:
            raise ValueError(f"用户不存在: {user_id}")
        session.delete(row)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_user_by_username(username: str) -> dict | None:
    """按用户名查找"""
    session = get_session()
    try:
        row = session.query(DbUser).filter(DbUser.username == username).first()
        if not row:
            return None
        return {
            "id": row.id,
            "username": row.username,
            "is_admin": bool(row.is_admin),
            "created_at": row.created_at,
        }
    finally:
        session.close()


def change_password(username: str, new_password: str) -> None:
    """修改指定用户的密码"""
    session = get_session()
    try:
        row = session.query(DbUser).filter(DbUser.username == username).first()
        if not row:
            raise ValueError(f"用户不存在: {username}")
        row.password_hash = hash_password(new_password)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
