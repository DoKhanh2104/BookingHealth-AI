"""
Tool: Geocoding — chuyển đổi địa chỉ sang toạ độ GPS (Nominatim / OpenStreetMap).
Không cần API key, hoàn toàn miễn phí.
"""
from langchain_core.tools import tool
import json
import urllib.request
import urllib.parse


@tool
def geocode_address(address: str) -> str:
    """
    Chuyển đổi địa chỉ (text) thành toạ độ GPS (latitude, longitude).
    Dùng để tìm phòng khám gần vị trí bệnh nhân khi họ cung cấp địa chỉ thay vì toạ độ.

    Args:
        address: Địa chỉ cần tra cứu, VD: '27 Sơn Thuỷ 2, Ngũ Hành Sơn, Đà Nẵng'.
                 Nên thêm 'Đà Nẵng' hoặc thành phố để kết quả chính xác hơn.

    Returns:
        JSON string chứa lat, lon và địa chỉ đã được chuẩn hoá.
    """
    try:
        # Thêm Đà Nẵng vào địa chỉ nếu chưa có để tăng độ chính xác
        query = address.strip()
        if "đà nẵng" not in query.lower() and "da nang" not in query.lower():
            query = query + ", Đà Nẵng, Việt Nam"

        params = urllib.parse.urlencode({
            "q": query,
            "format": "json",
            "limit": 1,
            "countrycodes": "vn",
            "accept-language": "vi",
        })
        url = f"https://nominatim.openstreetmap.org/search?{params}"

        req = urllib.request.Request(
            url,
            headers={"User-Agent": "BookingHealthAI/1.0 (contact@bookinghealth.vn)"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if not data:
            return json.dumps({
                "found": False,
                "message": f"Không tìm thấy toạ độ cho địa chỉ: '{address}'. "
                           "Vui lòng nhập địa chỉ chi tiết hơn hoặc cung cấp toạ độ (lat, lon).",
            }, ensure_ascii=False)

        result = data[0]
        lat = float(result["lat"])
        lon = float(result["lon"])
        display_name = result.get("display_name", address)

        return json.dumps({
            "found": True,
            "lat": lat,
            "lon": lon,
            "display_name": display_name,
            "original_address": address,
        }, ensure_ascii=False)

    except Exception as e:
        return json.dumps({
            "found": False,
            "message": f"Lỗi geocoding: {str(e)}. "
                       "Vui lòng cung cấp toạ độ GPS trực tiếp (lat, lon).",
        }, ensure_ascii=False)
