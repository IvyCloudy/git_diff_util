"""REST API：动态配置"""

from fastapi import APIRouter, Depends

from backend.auth import get_current_user
from backend.services import config_service

router = APIRouter(tags=["config"])


@router.get("/config", summary="获取系统配置")
async def get_config(_username: str = Depends(get_current_user)):
    return config_service.get_all_config()


@router.put("/config", summary="更新系统配置")
async def update_config(
    body: dict,
    _username: str = Depends(get_current_user),
):
    allowed = {"projects_root"}
    updates = {k: v for k, v in body.items() if k in allowed}
    if not updates:
        return {"ok": False, "detail": "无可更新的字段"}
    config_service.update_config(updates)
    return {"ok": True, "config": config_service.get_all_config()}
