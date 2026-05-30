"""
Tool: Tìm lịch khám trống của bác sĩ.
"""
from langchain_core.tools import tool
from app.db.connection import execute_query
from app.db import queries
import json


@tool
def check_doctor_schedule(doctor_id: int) -> str:
    """
    Kiểm tra lịch làm việc còn trống của bác sĩ trong những ngày sắp tới.

    Args:
        doctor_id: Mã bác sĩ (lấy từ kết quả tìm kiếm bác sĩ).

    Returns:
        Danh sách các slot khám còn trống dạng JSON string.
    """
    try:
        rows = execute_query(queries.AVAILABLE_SLOTS_BY_DOCTOR, {"doctor_id": doctor_id})
        if not rows:
            return json.dumps({
                "found": 0,
                "message": "Bác sĩ này hiện chưa có lịch khám trống trong thời gian tới.",
                "slots": [],
            }, ensure_ascii=False)

        slots_by_date: dict = {}
        doctor_name = rows[0]["doctor_name"] if rows else ""
        for r in rows:
            date_str = str(r["work_date"])
            if date_str not in slots_by_date:
                slots_by_date[date_str] = []
            if r.get("time_slot"):
                slots_by_date[date_str].append(str(r["time_slot"]))

        schedule = [
            {"date": d, "available_times": times}
            for d, times in slots_by_date.items()
        ]

        return json.dumps({
            "doctor_id": doctor_id,
            "doctor_name": doctor_name,
            "found": len(schedule),
            "schedule": schedule,
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
