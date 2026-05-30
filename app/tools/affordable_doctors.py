"""
Tool: Tìm bác sĩ có phí khám thấp nhất (tùy theo chuyên khoa).
"""
from langchain_core.tools import tool
from app.db.connection import execute_query
from app.db import queries
from app.tools.doctor_search import _normalize_specialty
import json


@tool
def find_affordable_doctors(specialty: str = None, max_fee: int = None, limit: int = 5) -> str:
    """
    Tìm bác sĩ có phí khám thấp nhất trong hệ thống BookingHealth.
    Có thể lọc theo chuyên khoa và giới hạn phí khám tối đa.

    Args:
        specialty: Tên chuyên khoa (VD: "Tim mạch", "Da liễu", "Thần kinh", "Răng Hàm Mặt"). Để trống = tất cả.
        max_fee: Phí khám tối đa (VND). VD: 500000 = dưới 500k. Để trống = không giới hạn.
        limit: Số lượng kết quả (mặc định 5).

    Returns:
        Danh sách bác sĩ giá rẻ nhất dạng JSON string.
    """
    try:
        search_term = _normalize_specialty(specialty)
        rows = execute_query(
            queries.AFFORDABLE_DOCTORS,
            {"specialty": search_term, "limit": min(limit, 10)},
        )
        if not rows and specialty:
            # Thử lại với từ đầu tiên
            first_word = specialty.strip().split()[0] if specialty.strip() else None
            if first_word and first_word != search_term:
                rows = execute_query(
                    queries.AFFORDABLE_DOCTORS,
                    {"specialty": first_word, "limit": min(limit, 10)},
                )

        if not rows:
            return json.dumps({
                "found": 0,
                "message": "Không tìm thấy bác sĩ nào có thông tin phí khám.",
                "doctors": [],
            }, ensure_ascii=False)

        result = []
        for r in rows:
            fee = r["consultation_fee"]
            # Lọc theo max_fee nếu có
            if max_fee is not None and fee is not None and float(fee) > max_fee:
                continue
            result.append({
                "doctor_id": r["doctor_id"],
                "name": r["full_name"],
                "specialties": r["specialties"] or "Chưa cập nhật",
                "fee": f"{int(fee):,} VND" if fee else "Chưa cập nhật",
                "fee_numeric": int(fee) if fee else None,
                "avg_rating": float(r["avg_rating"]) if r["avg_rating"] else "Chưa có đánh giá",
                "review_count": int(r["review_count"]),
                "clinic": r["clinic_name"] or "Chưa cập nhật",
                "address": r["clinic_address"] or "Chưa cập nhật",
            })

        if not result:
            msg = f"Không tìm thấy bác sĩ nào"
            if specialty:
                msg += f" chuyên khoa '{specialty}'"
            if max_fee:
                msg += f" với phí dưới {max_fee:,} VND"
            return json.dumps({"found": 0, "message": msg, "doctors": []}, ensure_ascii=False)

        return json.dumps({"found": len(result), "doctors": result}, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
