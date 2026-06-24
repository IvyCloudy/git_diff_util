"""REST API：用户管理（仅管理员）"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth import get_current_user_info
from backend.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


class CreateUserBody(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)
    is_admin: bool = False


class UpdateUserBody(BaseModel):
    password: str = Field("", max_length=128)
    is_admin: bool = False


def _require_admin(user: dict) -> None:
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="仅管理员可操作")


@router.get("", response_model=list[dict], summary="获取所有用户")
async def list_users(user: dict = Depends(get_current_user_info)):
    _require_admin(user)
    return user_service.list_users()


@router.post("", response_model=dict, summary="创建用户")
async def create_user(body: CreateUserBody, user: dict = Depends(get_current_user_info)):
    _require_admin(user)
    try:
        return user_service.create_user(
            username=body.username,
            password=body.password,
            is_admin=body.is_admin,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/{user_id}", response_model=dict, summary="修改用户")
async def update_user(
    user_id: str,
    body: UpdateUserBody,
    user: dict = Depends(get_current_user_info),
):
    _require_admin(user)

    # 禁止修改自己的密码导致把自己锁住
    current = user_service.get_user_by_username(user["username"])
    if current and current["id"] == user_id:
        # 允许修改自己，但不允许降级自己的管理员权限（防止 lock-out）
        if not body.is_admin:
            raise HTTPException(status_code=400, detail="不能取消自己的管理员权限")

    try:
        return user_service.update_user(
            user_id=user_id,
            password=body.password,
            is_admin=body.is_admin,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{user_id}", summary="删除用户")
async def delete_user(user_id: str, user: dict = Depends(get_current_user_info)):
    _require_admin(user)

    current = user_service.get_user_by_username(user["username"])
    if current and current["id"] == user_id:
        raise HTTPException(status_code=400, detail="不能删除自己")

    try:
        user_service.delete_user(user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}
