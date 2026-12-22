from datetime import UTC, date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends

from app.config import settings


def today() -> date:
    return datetime.now(ZoneInfo(settings().app_timezone)).date()


Today = Annotated[date, Depends(today)]


def utc_now() -> datetime:
    return datetime.now(UTC)


Now = Annotated[datetime, Depends(utc_now)]
