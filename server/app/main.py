from datetime import datetime

import pytz
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.auth import is_edit_window_open
from app.core.database import Base, engine
from app.core.edit_window import describe_window, get_settings, now_local
from app.models import incentive_slab_model, person_model, setting_model, user_model  # noqa: F401  (registers the tables)
from app.routers.admin_router import router as admin_router
from app.routers.auth_router import router as auth_router
from app.routers.dashboard_router import router as dashboard_router
from app.routers.people_router import router as people_router
from app.routers.settings_router import router as settings_router
from app.routers.tracker_router import router as tracker_router
from app.routers.reports_router import router as reports_router
from app.routers.admin_reports_router import router as admin_reports_router
from app.routers import operator_report_router
from app.routers import incentive_router

# Create tables if they don't exist yet
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Sample Room Management API",
    version="1.0.0",
    description="Backend API for Sample Room Capacity Reservation Tracker",
)

# Enable CORS for the Next.js frontend. allow_credentials is required for the login cookie.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(tracker_router)
app.include_router(admin_router)
app.include_router(people_router)
app.include_router(dashboard_router)
app.include_router(settings_router)
app.include_router(reports_router)
app.include_router(admin_reports_router)
app.include_router(operator_report_router.router)
app.include_router(incentive_router.router)


@app.get("/api/v1/health")
def health_check():
    return {"status": "online", "message": "Sample Room Backend is running successfully."}


@app.get("/api/v1/system-status")
def check_system_status():
    """Returns whether the editing window is currently open."""
    cfg = get_settings()
    now = datetime.now(pytz.timezone("Asia/Colombo"))
    return {
        "is_open": is_edit_window_open(),
        "current_time": now.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "rule": "Open at any time" if not cfg.restricted else f"Open only {describe_window(cfg)}",
    }