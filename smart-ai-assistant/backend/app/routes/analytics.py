"""Productivity analytics endpoint."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.analytics import AnalyticsOverviewResponse
from app.services.analytics_service import get_analytics_overview
from app.utils.rate_limit import limit_general
from app.utils.security import get_current_user

router = APIRouter(
    prefix="/api/analytics",
    tags=["Analytics"],
    dependencies=[Depends(limit_general)],
)


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def get_overview(
    tz_offset_minutes: int = Query(default=0, ge=-840, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return dashboard & analytics metrics computed from user's SQLite data."""
    return get_analytics_overview(db, current_user.id, tz_offset_minutes=tz_offset_minutes)
