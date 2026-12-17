from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import settings
from .core.logging import log
from .routes.applications import router as apps_router
from .routes.health import router as health_router
from .routes.inbox import router as inbox_router
from .routes.intel import router as intel_router
from .routes.invites import router as invites_router
from .routes.jobs import router as jobs_router
from .routes.metrics import router as metrics_router
from .routes.people import router as people_router
from .routes.product import router as product_router
from .routes.referral import router as referral_router
from .routes.runs import router as runs_router
from .routes.scoutforge import router as scoutforge_router
from .routes.submit import router as submit_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    missing = [
        k
        for k, v in {
            "SUPABASE_URL": settings.supabase_url,
            "SUPABASE_SERVICE_KEY": settings.supabase_service_key,
            "SUPABASE_JWT_SECRET": settings.supabase_jwt_secret,
            "OPENROUTER_API_KEY": settings.openrouter_api_key,
        }.items()
        if not v
    ]
    if missing:
        log.warning(f"starting with missing env (dev-bypass/degraded mode): {missing}")
    else:
        log.info("env check ok")
    yield


app = FastAPI(title="Job Application Automation Agent", lifespan=lifespan)

import os

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        o.strip()
        for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(jobs_router, tags=["jobs"])
app.include_router(people_router, tags=["people"])
app.include_router(apps_router, tags=["applications"])
app.include_router(health_router, tags=["health"])
app.include_router(submit_router, tags=["submit"])
app.include_router(inbox_router, tags=["inbox"])
app.include_router(referral_router, tags=["referral"])
app.include_router(invites_router, tags=["invites"])
app.include_router(metrics_router, tags=["metrics"])
app.include_router(intel_router, tags=["intel"])
app.include_router(product_router, tags=["product"])
app.include_router(runs_router, tags=["runs"])
app.include_router(scoutforge_router, tags=["scoutforge"])


@app.get("/")
def root():
    return {"service": "job-agent", "phases": "1-5"}
