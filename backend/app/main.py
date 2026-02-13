from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import Base, engine

# Import all models so they are registered on Base.metadata
import app.models  # noqa: F401

from app.api.auth import router as auth_router
from app.api.contacts import router as contacts_router
from app.api.campaigns import router as campaigns_router
from app.api.email_accounts import router as email_accounts_router
from app.api.templates import router as templates_router
from app.api.analytics import router as analytics_router
from app.api.warmup import router as warmup_router
from app.api.tracking import router as tracking_router
from app.api.webhooks import router as webhooks_router
from app.api.unsubscribe import router as unsubscribe_router
from app.api.team import router as team_router
from app.api.validation import router as validation_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Start background scheduler
    try:
        from app.services.scheduler import start_scheduler
        await start_scheduler()
    except Exception:
        pass  # Scheduler is optional, don't crash if it fails
    yield
    # Shutdown
    try:
        from app.services.scheduler import scheduler
        scheduler.shutdown()
    except Exception:
        pass
    await engine.dispose()


app = FastAPI(
    title="Cold Email Platform API",
    version="1.0.0",
    description="Backend API for cold email outreach platform",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://cold-email-platform-m0lc.onrender.com",
        "http://localhost:3000",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(auth_router)
app.include_router(contacts_router)
app.include_router(campaigns_router)
app.include_router(email_accounts_router)
app.include_router(templates_router)
app.include_router(analytics_router)
app.include_router(warmup_router)
app.include_router(tracking_router)
app.include_router(webhooks_router)
app.include_router(unsubscribe_router)
app.include_router(team_router)
app.include_router(validation_router)

# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": str(exc)},
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "1.0.0"}
