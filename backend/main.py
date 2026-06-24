#!/usr/bin/env python3
"""FastAPI 后端主入口"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.auth import router as auth_router
from backend.api.config import router as config_router
from backend.api.tasks import router as tasks_router
from backend.api.users import router as users_router
from backend.api.ws import router as ws_router
from backend.services.analysis_runner import get_progress_callback


def create_app() -> FastAPI:
    app = FastAPI(
        title="Git Diff 测试要点生成器",
        description="对比 Git 引用差异，通过 LLM 生成结构化测试要点（支持 Markdown / CSV）",
        version="0.2.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router, prefix="/api")
    app.include_router(config_router, prefix="/api")
    app.include_router(tasks_router, prefix="/api")
    app.include_router(users_router, prefix="/api")
    app.include_router(ws_router)

    @app.get("/api/health")
    async def health():
        import os

        return {
            "status": "ok",
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        }

    @app.on_event("startup")
    async def startup():
        # 初始化数据库（自动建表）
        from backend.database import init_db
        init_db()

        # 首次启动：将 .env 用户种子到 DB
        from backend.auth import seed_admin_user
        seed_admin_user()

        # 迁移 JSON 配置 → DB（首次）
        from backend.services.config_service import migrate_json_to_db
        migrate_json_to_db()

        loop = asyncio.get_running_loop()
        get_progress_callback().set_loop(loop)

    # ── 生产模式：服务前端静态文件 ──
    _serve_frontend(app)

    return app


def _serve_frontend(app: FastAPI) -> None:
    """如果 frontend/dist 存在，将其挂载为根路径（SPA 回退到 index.html）"""
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    static_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if not static_dir.exists() or not (static_dir / "index.html").exists():
        return

    assets_dir = static_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend_assets")

    # 非 API 路由 → 始终回退到 index.html（支持 SPA 路由）
    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        file_path = static_dir / full_path
        if file_path.is_file():
            return FileResponse(str(file_path))
        return FileResponse(str(static_dir / "index.html"))

    # 根路径
    @app.get("/")
    async def serve_root():
        return FileResponse(str(static_dir / "index.html"))


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
