"""
Tool: Tìm bác sĩ uy tín theo chuyên khoa và rating.
"""
from langchain_core.tools import tool
from app.db.connection import execute_query
from app.db import queries
import json
import re
from typing import Optional


def _normalize_specialty(specialty: Optional[str]) -> Optional[str]:
    """
    Chuẩn hoá tên chuyên khoa để tìm kiếm fuzzy tốt hơn.
    VD: 'Răng Hàm Mặt' → 'Răng'  (lấy từ đầu để dùng LIKE %Răng%)
    """
    if not specialty:
        return None
    # Loại bỏ ký tự đặc biệt, giữ chữ và khoảng trắng
    s = specialty.strip()
    # Lấy từ đầu tiên có nghĩa (tránh match sai khi AI viết không đúng)
    # Nếu tên > 3 từ, lấy từ đầu tiên để tìm kiếm rộng hơn
    words = s.split()
    if len(words) >= 2:
        # Trả về 2 từ đầu để tìm kiếm
        return " ".join(words[:2])
    return s


@tool
def find_top_doctors(specialty: str = None, limit: int = 5) -> str:
    """
    Tìm bác sĩ uy tín nhất (theo điểm đánh giá trung bình) trong hệ thống BookingHealth.
    Có thể lọc theo chuyên khoa.

    Args:
        specialty: Tên chuyên khoa (VD: "Tim mạch", "Da liễu", "Nhi khoa", "Thần kinh",
                   "Răng Hàm Mặt", "Sản phụ khoa", "Tai Mũi Họng"). Để trống = tất cả.
        limit: Số lượng kết quả trả về (mặc định 5).

    Returns:
        Danh sách bác sĩ dạng JSON string.
    """
    try:
        # Lấy từ đầu tiên của chuyên khoa để tìm kiếm fuzzy
        search_term = _normalize_specialty(specialty)
        rows = execute_query(
            queries.TOP_DOCTORS_BY_SPECIALTY,
            {"specialty": search_term, "limit": min(limit, 10)},
        )
        if not rows:
            if specialty:
                # Thử lại với từ đầu tiên
                first_word = specialty.strip().split()[0] if specialty.strip() else None
                if first_word and first_word != search_term:
                    rows = execute_query(
                        queries.TOP_DOCTORS_BY_SPECIALTY,
                        {"specialty": first_word, "limit": min(limit, 10)},
                    )
            if not rows:
                return json.dumps({
                    "found": 0,
                    "message": f"Chưa có bác sĩ chuyên khoa '{specialty}' trong hệ thống.",
                    "doctors": [],
                }, ensure_ascii=False)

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
