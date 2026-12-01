"""Aggregates all v1 routers."""

from fastapi import APIRouter

from app.api.v1 import auth, datasets, graphs, health, jobs

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(datasets.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(graphs.router)
