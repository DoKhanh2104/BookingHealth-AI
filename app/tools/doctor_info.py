"""
Tool: Tìm bác sĩ theo tên và xem thông tin chi tiết.
"""
from langchain_core.tools import tool
from app.db.connection import execute_query
from app.db import queries
import json


@tool
def search_doctor_by_name(name: str, limit: int = 5) -> str:
    """
    Tìm kiếm bác sĩ theo tên (tìm kiếm gần đúng, không cần viết đầy đủ).
    Dùng khi bệnh nhân hỏi về một bác sĩ cụ thể theo tên.

    Args:
        name: Tên bác sĩ cần tìm (VD: "Nguyễn", "Trần Đình Tùng", "Huyền").
        limit: Số kết quả tối đa (mặc định 5).

    Returns:
        Thông tin chi tiết bác sĩ dạng JSON string.
    """
    try:
        rows = execute_query(
            queries.SEARCH_DOCTOR_BY_NAME,
            {"name": name.strip(), "limit": min(limit, 10)},
        )
        if not rows:
            return json.dumps({
                "found": 0,
                "message": f"Không tìm thấy bác sĩ nào có tên chứa '{name}' trong hệ thống.",
                "doctors": [],
            }, ensure_ascii=False)

        result = []
        for r in rows:
            result.append({
                "doctor_id": r["doctor_id"],
                "name": r["full_name"],
                "specialties": r["specialties"] or "Chưa cập nhật",
                "biography": r["biography"] or "Chưa có thông tin",
                "avg_rating": float(r["avg_rating"]) if r["avg_rating"] else "Chưa có đánh giá",
                "review_count": int(r["review_count"]),
                "clinic": r["clinic_name"] or "Chưa cập nhật",
                "address": r["clinic_address"] or "Chưa cập nhật",
                "fee": f"{int(r['consultation_fee']):,} VND" if r["consultation_fee"] else "Chưa cập nhật",
                "phone": r["phone"] or "Chưa cập nhật",
            })

        return json.dumps({"found": len(result), "doctors": result}, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)


@tool
def get_system_stats() -> str:
    """
    Lấy thống kê tổng quan của hệ thống BookingHealth:
    tổng số bác sĩ, phòng khám, chuyên khoa, lịch đặt khám.
    Dùng khi bệnh nhân hỏi 'hệ thống có bao nhiêu bác sĩ?', 'BookingHealth có gì?', v.v.

    Returns:
        Thống kê dạng JSON string.
    """
    try:
        rows = execute_query(queries.SYSTEM_STATS, {})
        if not rows:
            return json.dumps({"error": "Không lấy được thống kê"}, ensure_ascii=False)
        r = rows[0]
        return json.dumps({
            "total_doctors": int(r["total_doctors"]),
            "total_clinics": int(r["total_clinics"]),
            "total_specialties": int(r["total_specialties"]),
            "total_appointments": int(r["total_appointments"]),
            "description": "Hệ thống BookingHealth — đặt lịch khám bệnh tại Đà Nẵng",
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
