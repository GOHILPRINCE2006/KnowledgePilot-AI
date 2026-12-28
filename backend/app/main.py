from fastapi import FastAPI

from app.api.applications import router as applications_router
from app.api.auth import router as auth_router
from app.api.departments import router as departments_router
from app.api.health import router as health_router
from app.api.invitations import router as invitations_router
from app.api.org import router as org_router
from app.api.password import router as password_router
from app.api.platform import router as platform_router

app = FastAPI(title="KnowledgePilot AI")

app.include_router(health_router, prefix="/api/v1")
app.include_router(applications_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(departments_router, prefix="/api/v1")
app.include_router(invitations_router, prefix="/api/v1")
app.include_router(org_router, prefix="/api/v1")
app.include_router(password_router, prefix="/api/v1")
app.include_router(platform_router, prefix="/api/v1")
