"""JWT 认证：生成/验证 token，依赖注入获取当前用户"""

import hashlib
import os
import time
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext

SECRET_KEY = os.getenv("JWT_SECRET", "git-diff-util-secret-key-change-me")
TOKEN_EXPIRE_DAYS = int(os.getenv("JWT_EXPIRE_DAYS", "30"))
ALGORITHM = "HS256"

security = HTTPBearer(auto_error=False)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def _load_env_users() -> dict[str, str]:
    """从环境变量 AUTH_USERS 加载用户（格式: user1:pass1,user2:pass2）"""
    raw = os.getenv("AUTH_USERS", "admin:admin123")
    users = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if ":" not in pair:
            continue
        name, pwd = pair.split(":", 1)
        users[name.strip()] = pwd.strip()
    return users


def _query_db_user(username: str) -> Optional[dict]:
    """从数据库查找用户，返回 {username, password_hash, is_admin} 或 None"""
    from backend.database import get_session
    from backend.models.db_models import DbUser

    session = get_session()
    try:
        row = session.query(DbUser).filter(DbUser.username == username).first()
        if row:
            return {
                "username": row.username,
                "password_hash": row.password_hash,
                "is_admin": bool(row.is_admin),
            }
        return None
    finally:
        session.close()


def verify_password(username: str, password: str) -> bool:
    """验证密码：优先查 DB（bcrypt 哈希），其次查环境变量（明文）"""
    db_user = _query_db_user(username)
    if db_user:
        return pwd_context.verify(password, db_user["password_hash"])

    # 回退到环境变量检查（向后兼容旧配置）
    env_users = _load_env_users()
    return env_users.get(username) == password


def create_token(username: str) -> str:
    payload = {
        "sub": username,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_EXPIRE_DAYS * 86400,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> str:
    """FastAPI 依赖：从 Header 或 Query 中提取 JWT，返回用户名"""
    token: Optional[str] = None

    if credentials:
        token = credentials.credentials
    if not token:
        token = request.query_params.get("token")
    if not token:
        raise HTTPException(status_code=401, detail="未提供认证令牌，请先登录")

    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="令牌无效或已过期，请重新登录")

    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=401, detail="令牌格式错误")

    return username


def get_user_id(username: str) -> str:
    """用户名 → 简短哈希（用于数据隔离）"""
    return hashlib.md5(username.encode()).hexdigest()[:8]


def is_admin(username: str) -> bool:
    """判断用户是否为管理员（优先查 DB，回退硬编码）"""
    db_user = _query_db_user(username)
    if db_user:
        return db_user["is_admin"]
    return username == "admin"


async def get_current_user_info(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    """FastAPI 依赖：返回 {"username": str, "is_admin": bool}"""
    username = await get_current_user(request, credentials)
    return {"username": username, "is_admin": is_admin(username)}


def seed_admin_user() -> None:
    """首次启动时：若 DB 中无用户，将 .env 中的 admin 种子写入 DB（bcrypt 哈希）"""
    from backend.database import get_session
    from backend.models.db_models import DbUser

    session = get_session()
    try:
        existing = session.query(DbUser).first()
        if existing:
            return  # DB 中已有用户，无需种子

        env_users = _load_env_users()
        admin_pwd = env_users.get("admin", "admin123")
        import uuid
        import datetime

        admin_row = DbUser(
            id=uuid.uuid4().hex[:12],
            username="admin",
            password_hash=hash_password(admin_pwd),
            is_admin=1,
            created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        )
        session.add(admin_row)

        # 其他非 admin 的 env 用户也写入 DB
        for name, pwd in env_users.items():
            if name == "admin":
                continue
            session.add(
                DbUser(
                    id=uuid.uuid4().hex[:12],
                    username=name,
                    password_hash=hash_password(pwd),
                    is_admin=0,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                )
            )

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
