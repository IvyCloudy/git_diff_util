"""认证 API：登录 / 注册 / 重置密码 / 获取当前用户"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth import (
    create_token,
    get_current_user_info,
    hash_password,
    verify_password,
    TOKEN_EXPIRE_DAYS,
    is_admin,
)
from backend.services import user_service

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    username: str
    token: str
    expires_in_days: int
    is_admin: bool


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class ResetPasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=1, max_length=128)


@router.post("/auth/login", response_model=LoginResponse, summary="用户登录")
async def login(body: LoginRequest):
    if not verify_password(body.username, body.password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_token(body.username)

    return LoginResponse(
        username=body.username,
        token=token,
        expires_in_days=TOKEN_EXPIRE_DAYS,
        is_admin=is_admin(body.username),
    )


@router.post("/auth/register", response_model=LoginResponse, summary="用户注册")
async def register(body: RegisterRequest):
    # 禁止注册 admin
    if body.username.lower() == "admin":
        raise HTTPException(status_code=400, detail="不允许使用该用户名")

    try:
        user = user_service.create_user(
            username=body.username,
            password=body.password,
            is_admin=False,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 创建用户专属目录
    from backend.services.config_service import get_projects_root

    projects_root = get_projects_root()
    user_dir = projects_root / body.username
    try:
        user_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass  # 目录创建失败不影响注册流程

    token = create_token(body.username)
    return LoginResponse(
        username=body.username,
        token=token,
        expires_in_days=TOKEN_EXPIRE_DAYS,
        is_admin=False,
    )


@router.put("/auth/reset-password", summary="重置密码（当前用户）")
async def reset_password(
    body: ResetPasswordRequest,
    user: dict = Depends(get_current_user_info),
):
    username = user["username"]

    # 验证旧密码
    if not verify_password(username, body.old_password):
        raise HTTPException(status_code=400, detail="原密码错误")

    try:
        user_service.change_password(username, body.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {"ok": True, "message": "密码已更新，请重新登录"}


@router.get("/auth/me", summary="获取当前用户信息")
async def get_me(user: dict = Depends(get_current_user_info)):
    return user
