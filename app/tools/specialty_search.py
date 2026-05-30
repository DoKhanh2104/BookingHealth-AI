"""
Tool: Tìm và liệt kê chuyên khoa y tế.
"""
from langchain_core.tools import tool
from app.db.connection import execute_query
from app.db import queries
import json


@tool
def list_specialties() -> str:
    """
    Liệt kê tất cả chuyên khoa y tế có trong hệ thống BookingHealth,
    kèm số lượng bác sĩ và mô tả.

    Returns:
        Danh sách chuyên khoa dạng JSON string.
    """
    try:
        rows = execute_query(queries.ALL_SPECIALTIES, {})
        if not rows:
            return json.dumps({"found": 0, "specialties": []}, ensure_ascii=False)

        result = [
            {
                "specialty_id": r["specialty_id"],
                "name": r["specialty_name"],
                "description": r["description"] or "Chưa có mô tả",
                "doctor_count": int(r["doctor_count"]),
            }
            for r in rows
        ]
        return json.dumps({"found": len(result), "specialties": result}, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
