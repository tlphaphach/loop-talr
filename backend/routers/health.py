from __future__ import annotations

from fastapi import APIRouter, Request

from backend.schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def get_health(request: Request) -> HealthResponse:
    health_service = request.app.state.health
    data = await health_service.get_health()
    return HealthResponse(**data)
