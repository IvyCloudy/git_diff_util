"""WebSocket：实时推送分析进度（支持 token 认证）"""

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.auth import decode_token
from backend.services import task_service

router = APIRouter()


@router.websocket("/ws/tasks/{task_id}")
async def websocket_task_progress(websocket: WebSocket, task_id: str):
    # 从 query params 获取 token 进行认证
    token = websocket.query_params.get("token", "")

    # 先接受连接再校验，以便发送错误消息
    await websocket.accept()

    if token:
        payload = decode_token(token)
        if not payload:
            await websocket.send_text(json.dumps({"error": "token invalid or expired"}))
            await websocket.close()
            return

    # 发送当前状态
    task = task_service.get_task(task_id)
    if task:
        await websocket.send_text(json.dumps(task.to_dict(), ensure_ascii=False))
    else:
        await websocket.send_text(json.dumps({"error": "task not found"}))
        await websocket.close()
        return

    # 订阅更新
    q = await task_service.subscribe(task_id)
    try:
        while True:
            data = await q.get()
            await websocket.send_text(json.dumps(data, ensure_ascii=False))
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        task_service.unsubscribe(task_id, q)
