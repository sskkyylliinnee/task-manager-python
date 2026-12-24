import logging
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api import router
from app.config import settings
from app.db import SessionDep, get_engine
from app.transfer import router as transfer_router
from app.updates import router as updates_router

logging.basicConfig(
    level=settings().log_level,
    stream=sys.stdout,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
get_engine()
app = FastAPI(title="Планер", version=__version__)
app.include_router(router)
app.include_router(transfer_router)
app.include_router(updates_router)
web = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=web), name="static")


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(web / "index.html")


@app.get("/health")
def health(db: SessionDep) -> dict[str, str]:
    db.execute(
        text(
            "SELECT tasks.transfer_id, preferences.check_updates, preferences.seen_version "
            "FROM tasks CROSS JOIN preferences LIMIT 0"
        )
    )
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    error = exc.errors()[0]
    field = str(error["loc"][-1])
    message = str(error.get("ctx", {}).get("error") or f"Проверьте поле «{field}»")
    return JSONResponse(status_code=422, content={"detail": message})


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logging.error("Ошибка базы данных: %s", type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "База данных недоступна"})
