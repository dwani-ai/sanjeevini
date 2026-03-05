from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from db.base import get_db

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Health check")
async def health(db: Session = Depends(get_db)) -> JSONResponse:
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    status = "ok" if db_ok else "degraded"
    return JSONResponse({"status": status, "service": "sanjeevini-server", "database": "ok" if db_ok else "error"})
