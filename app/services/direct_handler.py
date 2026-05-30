"""
Direct Handler — xử lý các intent đơn giản trực tiếp bằng SQL + template.
Không cần LLM, không tốn quota.
"""
import json
import logging
from datetime import datetime
from typing import Optional

from app.services.intent_classifier import ClassifiedIntent, Intent
from app.db.connection import execute_query
from app.db import queries
from app.tools.doctor_search import _normalize_specialty

log = logging.getLogger(__name__)

# ── Bản đồ triệu chứng → gợi ý khoa (dùng cho SYMPTOM_ADVICE) ──────────────
SYMPTOM_TO_SPECIALTY_GUIDE = {
    "Thần kinh": {
        "symptoms": ["đau đầu", "chóng mặt", "tê tay", "tê chân", "mất ngủ", "đột quỵ"],
        "why": "Các triệu chứng của bạn có thể liên quan đến hệ thần kinh.",
    },
    "Răng - Hàm - Mặt": {
        "symptoms": ["đau răng", "sâu răng", "viêm nướu", "nhổ răng", "hôi miệng"],
        "why": "Vấn đề của bạn liên quan đến răng miệng, cần khám chuyên khoa Răng - Hàm - Mặt.",
    },
    "Tim mạch": {
        "symptoms": ["đau ngực", "tim đập nhanh", "huyết áp cao", "khó thở"],
        "why": "Triệu chứng của bạn cần được đánh giá bởi bác sĩ Tim mạch.",
    },
    "Da liễu": {
        "symptoms": ["mụn", "nổi mẩn", "dị ứng da", "rụng tóc", "nấm da"],
        "why": "Các vấn đề về da cần khám chuyên khoa Da liễu.",
    },
    "Nhi khoa": {
        "symptoms": ["trẻ sốt", "trẻ ho", "em bé", "con nhỏ"],
        "why": "Sức khoẻ của bé cần được chăm sóc bởi bác sĩ Nhi khoa.",
    },
    "Tiêu hóa": {
        "symptoms": ["đau dạ dày", "trào ngược", "táo bón", "tiêu chảy"],
        "why": "Triệu chứng tiêu hoá cần được khám bởi bác sĩ chuyên khoa Tiêu hóa.",
    },
    "Tai Mũi Họng": {
        "symptoms": ["viêm họng", "nghẹt mũi", "viêm xoang", "ù tai"],
        "why": "Các vấn đề về tai, mũi, họng cần khám chuyên khoa TMH.",
    },
}


def _format_doctors(rows: list, title: str = "") -> str:
    """Format danh sách bác sĩ thành text đẹp."""
    if not rows:
        return "Hiện chưa có thông tin bác sĩ phù hợp trong hệ thống."

    lines = [f"**{title}**\n"] if title else []
    for i, r in enumerate(rows[:5], 1):
        fee = f"{int(r['consultation_fee']):,} VND" if r.get("consultation_fee") else "Chưa cập nhật"
        rating = f"{float(r['avg_rating']):.1f}⭐" if r.get("avg_rating") else "Chưa có đánh giá"
        lines.append(
            f"**{i}. 👨‍⚕️ {r['full_name']}**\n"
            f"   🏥 {r.get('clinic_name') or 'Chưa cập nhật'}\n"
            f"   📍 {r.get('clinic_address') or 'Chưa cập nhật'}\n"
            f"   💰 Phí khám: {fee} | ⭐ Đánh giá: {rating} ({r.get('review_count', 0)} lượt)\n"
        )

    lines.append("\nBạn có muốn xem lịch khám trống của bác sĩ nào không? 🗓")
    return "\n".join(lines)


def _format_specialties(rows: list) -> str:
    """Format danh sách chuyên khoa."""
    if not rows:
        return "Hiện chưa có dữ liệu chuyên khoa."

    lines = ["**🏥 Danh sách chuyên khoa tại BookingHealth:**\n"]
    for r in rows:
        count = int(r["doctor_count"])
        if count > 0:
            lines.append(
                f"• **{r['specialty_name']}** — {count} bác sĩ\n"
                f"  _{r['description'] or ''}_"
            )

    lines.append("\nBạn muốn tìm bác sĩ theo chuyên khoa nào? 😊")
    return "\n".join(lines)


# ── Handlers cho từng intent ──────────────────────────────────────────────────

def handle_greeting() -> str:
    hour = datetime.now().hour
    if 5 <= hour < 12:
        time_greet = "Chào buổi sáng"
    elif 12 <= hour < 18:
        time_greet = "Chào buổi chiều"
    else:
        time_greet = "Chào buổi tối"

    return (
        f"👋 {time_greet}! Tôi là trợ lý AI của **BookingHealth**.\n\n"
        "Tôi có thể giúp bạn:\n"
        "• 🔍 Tìm bác sĩ phù hợp theo chuyên khoa\n"
        "• 💡 Tư vấn chuyên khoa phù hợp với triệu chứng\n"
        "• 💰 So sánh phí khám bệnh\n"
        "• 📍 Tìm phòng khám gần bạn nhất\n"
        "• 🗓 Kiểm tra lịch khám trống\n\n"
        "Bạn muốn hỏi gì hôm nay? 😊"
    )


def handle_platform_info() -> str:
    try:
        rows = execute_query(queries.SYSTEM_STATS, {})
        r = rows[0] if rows else {}
        return (
            "**📊 Giới thiệu về BookingHealth:**\n\n"
            f"BookingHealth là nền tảng đặt lịch khám bệnh trực tuyến tại **Đà Nẵng**, giúp bạn:\n"
            f"• Tìm và đặt lịch với bác sĩ phù hợp nhanh chóng\n"
            f"• So sánh phí khám và xem đánh giá từ bệnh nhân khác\n"
            f"• Nhận nhắc nhở lịch hẹn tự động\n\n"
            f"**Hệ thống hiện có:**\n"
            f"• 👨‍⚕️ **{r.get('total_doctors', '?')} bác sĩ** đã xác minh\n"
            f"• 🏥 **{r.get('total_clinics', '?')} phòng khám/cơ sở y tế**\n"
            f"• 🩺 **{r.get('total_specialties', '?')} chuyên khoa**\n\n"
            "Bạn muốn tìm bác sĩ hoặc đặt lịch khám không? 😊"
        )
    except Exception:
        return (
            "**BookingHealth** — Nền tảng đặt lịch khám bệnh tại Đà Nẵng.\n"
            "Tôi có thể giúp bạn tìm bác sĩ, so sánh phí khám và đặt lịch hẹn.\n"
            "Bạn muốn bắt đầu từ đâu? 😊"
        )


def handle_list_specialties() -> str:
    try:
        rows = execute_query(queries.ALL_SPECIALTIES, {})
        return _format_specialties(rows)
    except Exception as e:
        log.error("handle_list_specialties error: %s", e)
        return "Xin lỗi, không lấy được danh sách chuyên khoa lúc này."


def handle_find_doctor(specialty: Optional[str], limit: int = 5) -> str:
    try:
        search_term = _normalize_specialty(specialty) if specialty else None
        rows = execute_query(
            queries.TOP_DOCTORS_BY_SPECIALTY,
            {"specialty": search_term, "limit": limit},
        )
        title = f"Bác sĩ chuyên khoa {specialty}:" if specialty else "Bác sĩ uy tín nhất:"
        return _format_doctors(rows, title)
    except Exception as e:
        log.error("handle_find_doctor error: %s", e)
        return "Xin lỗi, không tìm được bác sĩ lúc này."


def handle_find_affordable(specialty: Optional[str], max_fee: Optional[int] = None) -> str:
    try:
        search_term = _normalize_specialty(specialty) if specialty else None
        rows = execute_query(
            queries.AFFORDABLE_DOCTORS,
            {"specialty": search_term, "limit": 8},
        )

        # Lọc theo max_fee nếu có
        if max_fee:
            rows = [r for r in rows if r.get("consultation_fee") and float(r["consultation_fee"]) <= max_fee]

        fee_str = f" dưới {max_fee:,} VND" if max_fee else ""
        specialty_str = f" chuyên khoa {specialty}" if specialty else ""
        title = f"Bác sĩ{specialty_str} phí khám thấp nhất{fee_str}:"
        return _format_doctors(rows, title)
    except Exception as e:
        log.error("handle_find_affordable error: %s", e)
        return "Xin lỗi, không tìm được thông tin phí khám lúc này."


def handle_symptom_advice(specialty: Optional[str], question: str) -> Optional[str]:
    """
    Trả lời tư vấn triệu chứng đơn giản.
    Nếu specialty đã xác định được → trả về lời khuyên + tìm BS.
    Nếu không → trả None để fallback LLM.
    """
    if not specialty:
        return None  # Để LLM xử lý vì không đủ thông tin

    guide = SYMPTOM_TO_SPECIALTY_GUIDE.get(specialty)
    why = guide["why"] if guide else f"Triệu chứng của bạn có thể liên quan đến chuyên khoa **{specialty}**."

    try:
        search_term = _normalize_specialty(specialty)
        rows = execute_query(
            queries.TOP_DOCTORS_BY_SPECIALTY,
            {"specialty": search_term, "limit": 3},
        )

        doctor_lines = []
        for i, r in enumerate(rows[:3], 1):
            fee = f"{int(r['consultation_fee']):,} VND" if r.get("consultation_fee") else "Chưa cập nhật"
            rating = f"{float(r['avg_rating']):.1f}⭐" if r.get("avg_rating") else "?"
            doctor_lines.append(
                f"**{i}. {r['full_name']}** — {r.get('clinic_name', '')} | 💰 {fee} | {rating}"
            )

        doctor_section = "\n".join(doctor_lines) if doctor_lines else "Hiện chưa có bác sĩ."

        return (
            f"💡 {why}\n\n"
            f"**Chuyên khoa phù hợp: {specialty}**\n\n"
            f"Một số bác sĩ gợi ý:\n{doctor_section}\n\n"
            f"⚠️ _Lưu ý: Đây chỉ là gợi ý, bạn nên đến gặp bác sĩ để được chẩn đoán chính xác._\n"
            f"Bạn muốn xem thêm thông tin về bác sĩ nào không? 🗓"
        )
    except Exception as e:
        log.error("handle_symptom_advice error: %s", e)
        return None


def handle_doctor_by_name(name: str) -> str:
    try:
        rows = execute_query(
            queries.SEARCH_DOCTOR_BY_NAME,
            {"name": name, "limit": 3},
        )
        if not rows:
            return f"Không tìm thấy bác sĩ nào có tên chứa '**{name}**' trong hệ thống."

        lines = [f"**Kết quả tìm kiếm bác sĩ '{name}':**\n"]
        for r in rows:
            fee = f"{int(r['consultation_fee']):,} VND" if r.get("consultation_fee") else "Chưa cập nhật"
            rating = f"{float(r['avg_rating']):.1f}⭐" if r.get("avg_rating") else "Chưa có"
            lines.append(
                f"**👨‍⚕️ {r['full_name']}** (ID: {r['doctor_id']})\n"
                f"• 🩺 Chuyên khoa: {r.get('specialties') or 'Chưa cập nhật'}\n"
                f"• 🏥 {r.get('clinic_name') or 'Chưa cập nhật'}\n"
                f"• 📍 {r.get('clinic_address') or 'Chưa cập nhật'}\n"
                f"• 💰 Phí khám: {fee} | ⭐ {rating} ({r.get('review_count', 0)} đánh giá)\n"
                f"• 📝 {r.get('biography') or 'Chưa có thông tin'}\n"
            )

        lines.append("Bạn muốn xem lịch khám trống của bác sĩ này không? 🗓")
        return "\n".join(lines)
    except Exception as e:
        log.error("handle_doctor_by_name error: %s", e)
        return "Xin lỗi, không tìm được thông tin bác sĩ lúc này."


def handle_booking_guide() -> str:
    return (
        "**📋 Hướng dẫn đặt lịch khám tại BookingHealth:**\n\n"
        "**Bước 1:** Tìm bác sĩ phù hợp\n"
        "→ Dùng chatbox này để tôi gợi ý bác sĩ theo triệu chứng hoặc chuyên khoa\n\n"
        "**Bước 2:** Chọn thời gian khám\n"
        "→ Xem lịch trống của bác sĩ trên trang web BookingHealth\n\n"
        "**Bước 3:** Xác nhận đặt lịch\n"
        "→ Điền thông tin cá nhân và xác nhận lịch hẹn\n\n"
        "**Bước 4:** Nhận thông báo\n"
        "→ Hệ thống sẽ gửi nhắc nhở qua email/SMS trước ngày khám\n\n"
        "💡 _Bạn muốn tôi tìm bác sĩ và chuyên khoa phù hợp với bạn không?_"
    )


# ── Main router ───────────────────────────────────────────────────────────────

def handle_direct(classified: ClassifiedIntent, question: str) -> Optional[str]:
    """
    Xử lý intent trực tiếp (không qua LLM).
    Trả về None nếu cần fallback sang LLM.
    """
    intent = classified.intent

    if intent == Intent.GREETING:
        return handle_greeting()

    if intent == Intent.PLATFORM_INFO:
        return handle_platform_info()

    if intent == Intent.LIST_SPECIALTIES:
        return handle_list_specialties()

    if intent == Intent.BOOKING_GUIDE:
        return handle_booking_guide()

    if intent == Intent.FIND_DOCTOR:
        return handle_find_doctor(classified.specialty)

    if intent == Intent.FIND_AFFORDABLE:
        return handle_find_affordable(classified.specialty, classified.max_fee)

    if intent == Intent.DOCTOR_BY_NAME and classified.doctor_name:
        return handle_doctor_by_name(classified.doctor_name)

    if intent == Intent.SYMPTOM_ADVICE:
        result = handle_symptom_advice(classified.specialty, question)
        return result  # None → fallback LLM

    # FIND_NEARBY và CHECK_SCHEDULE → cần geocoding/ID → fallback LLM
    return None
