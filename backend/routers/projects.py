from __future__ import annotations

from fastapi import APIRouter, Request, status

from backend.core.errors import AppError
from backend.schemas import ProjectCreate, ProjectListResponse, ProjectResponse, ProjectUpdate

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _not_found(project_id: str) -> AppError:
    return AppError(
        error_code="PROJECT_NOT_FOUND",
        status_code=404,
        message_en=f"Project '{project_id}' was not found.",
        message_vi=f"Không tìm thấy dự án '{project_id}'.",
        suggestion_en="Return to the Projects Dashboard and select an existing project.",
        suggestion_vi="Quay lại Bảng điều khiển Dự án và chọn một dự án hiện có.",
    )


@router.get("", response_model=ProjectListResponse)
async def list_projects(request: Request) -> ProjectListResponse:
    repo = request.app.state.projects_repo
    items = await repo.list_all()
    return ProjectListResponse(projects=[ProjectResponse(**item) for item in items])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(payload: ProjectCreate, request: Request) -> ProjectResponse:
    repo = request.app.state.projects_repo
    storage = request.app.state.storage
    created = await repo.create(title=payload.title, story_source=payload.story_source)
    storage.ensure_project_dir(created["id"])
    return ProjectResponse(**created)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str, request: Request) -> ProjectResponse:
    repo = request.app.state.projects_repo
    project = await repo.get(project_id)
    if not project:
        raise _not_found(project_id)
    return ProjectResponse(**project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(project_id: str, payload: ProjectUpdate, request: Request) -> ProjectResponse:
    repo = request.app.state.projects_repo
    fields = payload.model_dump(exclude_unset=True)
    updated = await repo.update(project_id, fields)
    if not updated:
        raise _not_found(project_id)
    return ProjectResponse(**updated)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: str, request: Request) -> None:
    repo = request.app.state.projects_repo
    storage = request.app.state.storage
    deleted = await repo.delete(project_id)
    if not deleted:
        raise _not_found(project_id)
    storage.delete_project_dir(project_id)
