from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    achievements,
    admin,
    auth,
    capabilities,
    codes,
    demands,
    dispatches,
    dockings,
    enterprises,
    files,
    interactions,
    notifications,
    projects,
    search,
    stats,
    teams,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(enterprises.router)
api_router.include_router(teams.router)
api_router.include_router(codes.router)
api_router.include_router(capabilities.router)
api_router.include_router(demands.router)
api_router.include_router(achievements.router)
api_router.include_router(dispatches.router)
api_router.include_router(dockings.router)
api_router.include_router(projects.router)
api_router.include_router(search.router)
api_router.include_router(interactions.router)
api_router.include_router(notifications.router)
api_router.include_router(files.router)
api_router.include_router(stats.router)
api_router.include_router(admin.router)
