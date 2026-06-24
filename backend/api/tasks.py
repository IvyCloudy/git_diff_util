"""REST API：任务管理 + 仓库信息"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth import get_current_user, get_current_user_info
from backend.models.task import OutputFormat, TaskStatus
from backend.services import repo_service, task_service

router = APIRouter(tags=["tasks"])


# ── 项目 / commit 查询 ──────────────────────────────

@router.get("/repos", response_model=list[dict], summary="获取 Git 项目列表")
async def list_repos(user: dict = Depends(get_current_user_info)):
    return repo_service.scan_projects(user["username"], is_admin=user["is_admin"])


@router.get("/repos/{project_name}/branches", summary="获取项目分支列表")
async def list_branches_api(
    project_name: str,
    user: dict = Depends(get_current_user_info),
):
    projects = {p["name"]: p["path"] for p in repo_service.scan_projects(
        user["username"], is_admin=user["is_admin"]
    )}
    if project_name not in projects:
        raise HTTPException(status_code=404, detail=f"项目不存在: {project_name}")
    return repo_service.list_branches(projects[project_name])


@router.post("/repos/remote-branches", summary="获取远程仓库分支列表")
async def remote_branches(
    body: dict,
    _user: dict = Depends(get_current_user_info),
):
    url = (body.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="请输入 Git 仓库地址")
    # 只允许 HTTP(S) 和 git@ 协议
    if not (url.startswith("http://") or url.startswith("https://") or url.startswith("git@")):
        raise HTTPException(status_code=400, detail="仅支持 HTTP(S) 或 SSH Git 地址")
    try:
        return repo_service.list_remote_branches(url)
    except RuntimeError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/repos/clone", summary="克隆远程仓库")
async def clone_repo_api(
    body: dict,
    user: dict = Depends(get_current_user_info),
):
    url = (body.get("url") or "").strip()
    branch = (body.get("branch") or "main").strip()
    if not url:
        raise HTTPException(status_code=400, detail="请输入 Git 仓库地址")
    if not (url.startswith("http://") or url.startswith("https://") or url.startswith("git@")):
        raise HTTPException(status_code=400, detail="仅支持 HTTP(S) 或 SSH Git 地址")

    try:
        result = repo_service.clone_repo(url, branch, user["username"])
        return {"ok": True, "repo": result}
    except RuntimeError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"克隆失败: {e}")


@router.get("/repos/{project_name}/commits", summary="获取项目 commit 历史")
async def list_commits(
    project_name: str,
    limit: int = Query(50, ge=5, le=200),
    branch: str = Query("", description="分支名"),
    since: str = Query("", description="起始日期 YYYY-MM-DD"),
    until: str = Query("", description="截止日期 YYYY-MM-DD"),
    user: dict = Depends(get_current_user_info),
):
    projects = {p["name"]: p["path"] for p in repo_service.scan_projects(
        user["username"], is_admin=user["is_admin"]
    )}
    if project_name not in projects:
        raise HTTPException(status_code=404, detail=f"项目不存在: {project_name}")
    commits = repo_service.get_commits(
        projects[project_name],
        limit=limit,
        branch=branch,
        since=since,
        until=until,
    )
    return commits


# ── 任务管理 ────────────────────────────────────────

@router.post("/tasks", response_model=dict, summary="创建分析任务")
async def create_task(
    user: dict = Depends(get_current_user_info),
    base_ref: str = Query(..., description="基准 commit hash"),
    head_ref: str = Query(..., description="目标 commit hash"),
    repo_path: str = Query(..., description="Git 仓库完整路径"),
    project_name: str = Query("", description="项目名称（用于展示）"),
    format: str = Query("md", description="输出格式: md | csv"),
    diff_mode: str = Query("two-dot", description="Diff 模式"),
    max_chunks: int = Query(0, description="最大分析块数"),
    workers: int = Query(3, description="并行 workers"),
):
    from backend.auth import get_user_id

    username = user["username"]
    user_id = get_user_id(username)
    out_fmt = OutputFormat.CSV if format == "csv" else OutputFormat.MARKDOWN

    task = task_service.create_task(
        user_id=user_id,
        username=username,
        base_ref=base_ref,
        head_ref=head_ref,
        repo_path=repo_path,
        project_name=project_name,
        diff_mode=diff_mode,
        output_format=out_fmt,
        max_chunks=max_chunks,
        workers=workers,
    )
    task_service.run_analysis(task.id)
    return task.to_dict()


@router.get("/tasks", response_model=list[dict], summary="获取任务列表")
async def list_tasks(
    user: dict = Depends(get_current_user_info),
    limit: int = Query(100, ge=10, le=500, description="每页数量"),
    offset: int = Query(0, ge=0, description="偏移量"),
):
    from backend.auth import get_user_id

    # 管理员查看全部任务，普通用户只看自己的
    if user["is_admin"]:
        tasks = task_service.list_tasks(limit=limit, offset=offset)
    else:
        user_id = get_user_id(user["username"])
        tasks = task_service.list_tasks(user_id=user_id, limit=limit, offset=offset)

    # 列表接口不返回完整 report 内容，减少数据传输量
    return [t.to_dict(include_full_report=False) for t in tasks]


@router.get("/tasks/{task_id}", response_model=dict, summary="获取任务详情")
async def get_task(task_id: str, user: dict = Depends(get_current_user_info)):
    from backend.auth import get_user_id

    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    # 管理员可查看所有，普通用户只能看自己的
    if not user["is_admin"] and task.user_id != get_user_id(user["username"]):
        raise HTTPException(status_code=403, detail="无权访问")
    return task.to_dict()


@router.get("/tasks/{task_id}/report", summary="下载测试报告")
async def download_report(task_id: str, user: dict = Depends(get_current_user_info)):
    from backend.auth import get_user_id
    from fastapi.responses import PlainTextResponse

    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    # 管理员可下载所有，普通用户只能下载自己的
    if not user["is_admin"] and task.user_id != get_user_id(user["username"]):
        raise HTTPException(status_code=403, detail="无权访问")
    if task.status != TaskStatus.DONE:
        raise HTTPException(status_code=400, detail="任务尚未完成")

    content = task.report or ""
    if task.output_format == OutputFormat.CSV:
        media = "text/csv; charset=utf-8-sig"
        ext = "csv"
    else:
        media = "text/markdown; charset=utf-8"
        ext = "md"

    return PlainTextResponse(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="test-points-{task.id}.{ext}"'
        },
    )


@router.post("/tasks/{task_id}/retry", response_model=dict, summary="重试失败任务")
async def retry_task(task_id: str, user: dict = Depends(get_current_user_info)):
    from backend.auth import get_user_id

    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if not user["is_admin"] and task.user_id != get_user_id(user["username"]):
        raise HTTPException(status_code=403, detail="无权操作")

    try:
        task_service.retry_task(task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    updated = task_service.get_task(task_id)
    return updated.to_dict() if updated else {}


@router.post("/tasks/{task_id}/cancel", response_model=dict, summary="取消正在运行的任务")
async def cancel_task_api(task_id: str, user: dict = Depends(get_current_user_info)):
    from backend.auth import get_user_id

    task = task_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if not user["is_admin"] and task.user_id != get_user_id(user["username"]):
        raise HTTPException(status_code=403, detail="无权操作")

    try:
        updated = task_service.cancel_task(task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return updated.to_dict()
