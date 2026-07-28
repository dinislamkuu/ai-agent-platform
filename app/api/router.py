"""Корневой роутер публичного HTTP API."""

from fastapi import APIRouter

from app.api.v1.agent_runs import router as agent_runs_router
from app.api.v1.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(agent_runs_router)
