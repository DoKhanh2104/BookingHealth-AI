"""
Tool: Tìm BÁC SĨ theo CHUYÊN KHOA gần vị trí bệnh nhân nhất.

Khác với find_nearby_clinics (chỉ tìm phòng khám gần, KHÔNG quan tâm chuyên khoa):
tool này CHỈ trả về bác sĩ có đúng chuyên khoa cần tìm, đã sắp xếp theo khoảng cách.
Dùng cho câu hỏi kiểu "Tìm bác sĩ Cơ xương khớp gần tôi".
"""
import json

from langchain_core.tools import tool

from app.db.connection import execute_query
from app.db import queries
from app.tools.doctor_search import _normalize_specialty


@tool
def find_nearby_doctors_by_specialty(
    user_lat: float,
    user_lon: float,
    specialty: str,
    radius_km: float = 10.0,
    limit: int = 5,
) -> str:
    """
    Tìm BÁC SĨ theo CHUYÊN KHOA gần vị trí bệnh nhân nhất (sắp xếp theo khoảng cách).

    CHỈ trả về bác sĩ THỰC SỰ có chuyên khoa cần tìm — KHÔNG trả về phòng khám
    gần nhưng không có bác sĩ chuyên khoa đó. Đây là cách đúng để trả lời
    "tìm bác sĩ khoa X gần tôi": ưu tiên có đúng chuyên khoa, rồi mới tới khoảng cách.

    Dùng khi bệnh nhân muốn tìm bác sĩ một CHUYÊN KHOA cụ thể ở GẦN vị trí của họ
    (VD: "Tìm bác sĩ Cơ xương khớp gần tôi", "bác sĩ Tim mạch gần nhà").
    KHÔNG dùng find_nearby_clinics rồi tự lọc chuyên khoa cho mục đích này.

    Args:
        user_lat: Vĩ độ của bệnh nhân (latitude). VD: 16.0471
        user_lon: Kinh độ của bệnh nhân (longitude). VD: 108.2069
        specialty: Tên chuyên khoa cần tìm (VD: "Cơ xương khớp", "Tim mạch").
        radius_km: Bán kính tìm kiếm tính bằng km (mặc định 10 km).
        limit: Số lượng bác sĩ trả về (mặc định 5).

    Returns:
        Danh sách bác sĩ (kèm phòng khám + khoảng cách) dạng JSON string,
        đã sắp xếp theo khoảng cách gần nhất.
    """
    try:
        if not specialty or not specialty.strip():
            return json.dumps({"error": "Cần cung cấp tên chuyên khoa."}, ensure_ascii=False)

        search_spec = _normalize_specialty(specialty)
        rows = execute_query(
            queries.NEARBY_DOCTORS_BY_SPECIALTY,
            {
                "user_lat": user_lat,
                "user_lon": user_lon,
                "specialty": search_spec,
                "radius_km": radius_km,
                "limit": min(limit, 10),
            },
        )
        if not rows:
            return json.dumps({
                "found": 0,
                "message": (
                    f"Không tìm thấy bác sĩ chuyên khoa '{specialty}' trong bán kính "
                    f"{radius_km:g} km. Bạn có muốn mở rộng phạm vi tìm kiếm không?"
                ),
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
                "distance_km": float(r["distance_km"]),
                "fee": f"{int(r['consultation_fee']):,} VND" if r["consultation_fee"] else "Chưa cập nhật",
            })

        return json.dumps({"found": len(result), "doctors": result}, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
