"""Health check endpoint."""
from fastapi import APIRouter
from app.db.connection import execute_query

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Health check")
def health_check():
    """Kiểm tra trạng thái service và kết nối DB."""
    db_status = "ok"
    try:
        execute_query("SELECT 1", {})
    except Exception as e:
        db_status = f"error: {str(e)}"

    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "service": "bookinghealth-ai",
        "database": db_status,
    }
