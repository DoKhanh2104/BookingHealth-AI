"""
Tool: Tìm phòng khám gần bệnh nhân nhất dựa theo toạ độ GPS (Haversine formula).
"""
from langchain_core.tools import tool
from app.db.connection import execute_query
from app.db import queries
import json


@tool
def find_nearby_clinics(user_lat: float, user_lon: float, radius_km: float = 5.0, limit: int = 5) -> str:
    """
    Tìm phòng khám/cơ sở y tế gần vị trí của bệnh nhân nhất, sử dụng toạ độ GPS.
    Công thức Haversine được tính trực tiếp trong MySQL.

    Args:
        user_lat: Vĩ độ của bệnh nhân (latitude). VD: 16.0471
        user_lon: Kinh độ của bệnh nhân (longitude). VD: 108.2069
        radius_km: Bán kính tìm kiếm tính bằng km (mặc định 5 km).
        limit: Số lượng kết quả trả về (mặc định 5).

    Returns:
        Danh sách phòng khám gần nhất dạng JSON string.
    """
    try:
        rows = execute_query(
            queries.NEARBY_CLINICS,
            {
                "user_lat": user_lat,
                "user_lon": user_lon,
                "radius_km": radius_km,
                "limit": min(limit, 10),
            },
        )
        if not rows:
            return json.dumps({
                "found": 0,
                "message": f"Không tìm thấy phòng khám nào trong bán kính {radius_km} km.",
                "clinics": [],
            }, ensure_ascii=False)

        result = []
        for r in rows:
            result.append({
                "clinic_id": r["clinic_id"],
                "name": r["clinic_name"],
                "address": r["address"] or "Chưa cập nhật",
                "distance_km": float(r["distance_km"]),
                "doctor_count": int(r["doctor_count"]),
                "coordinates": {
                    "lat": float(r["latitude"]) if r["latitude"] else None,
                    "lon": float(r["longitude"]) if r["longitude"] else None,
                },
            })

        return json.dumps({"found": len(result), "clinics": result}, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Lỗi truy vấn: {str(e)}"}, ensure_ascii=False)
