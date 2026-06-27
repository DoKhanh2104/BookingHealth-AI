"""
Tool: Tìm bác sĩ theo TÊN PHÒNG KHÁM (lọc thêm theo chuyên khoa nếu có).
Dùng cho câu hỏi kiểu "Phòng khám X có bác sĩ khoa Y không?".
"""
import json
from typing import Optional

from langchain_core.tools import tool

from app.db.connection import execute_query
from app.db import queries
from app.tools.doctor_search import _normalize_specialty


@tool
def find_doctors_by_clinic(clinic_name: str, specialty: Optional[str] = None, limit: int = 5) -> str:
    """
    Tìm bác sĩ làm việc tại một PHÒNG KHÁM cụ thể (theo tên phòng khám), có thể lọc thêm theo chuyên khoa.
    Dùng khi bệnh nhân hỏi về bác sĩ của một phòng khám nhất định
    (VD: "Phòng khám Đa khoa Tâm Trí có bác sĩ Tai Mũi Họng không?").

    Args:
        clinic_name: Tên (một phần) phòng khám (VD: "Tâm Trí", "Hoàn Mỹ", "Family").
        specialty: Tên chuyên khoa cần lọc (VD: "Tai Mũi Họng"). Để trống = mọi chuyên khoa.
        limit: Số kết quả tối đa (mặc định 5).

    Returns:
        Danh sách bác sĩ dạng JSON string (gồm doctor_id, name, specialties, rating, fee, clinic...).
    """
    try:
        if not clinic_name or not clinic_name.strip():
            return json.dumps({"error": "Cần cung cấp tên phòng khám."}, ensure_ascii=False)

        search_spec = _normalize_specialty(specialty) if specialty else None
        rows = execute_query(
            queries.DOCTORS_BY_CLINIC,
            {"clinic": clinic_name.strip(), "specialty": search_spec, "limit": min(limit, 10)},
        )

        if not rows:
            msg = "Không tìm thấy bác sĩ"
            if specialty:
                msg += f" chuyên khoa '{specialty}'"
            msg += f" tại phòng khám '{clinic_name}'."
            return json.dumps({"found": 0, "message": msg, "doctors": []}, ensure_ascii=False)

        result = []
        for r in rows:
            result.append({
                "doctor_id": r["doctor_id"],
                "name": r["full_name"],
                "specialties": r["specialties"] or "Chưa cập nhật",
                "avg_rating": float(r["avg_rating"]) if r["avg_rating"] else "Chưa có đánh giá",
                "review_count": int(r["review_count"]),
                "clinic": r["clinic_name"] or "Chưa cập nhật",
                "address": r["clinic_address"] or "Chưa cập nhật",
                "fee": f"{int(r['consultation_fee']):,} VND" if r["consultation_fee"] else "Chưa cập nhật",
            })

        return json.dumps({"found": len(result), "doctors": result}, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
