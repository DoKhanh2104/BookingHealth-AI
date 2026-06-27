"""
Intent Classifier — phân loại ý định người dùng bằng pattern matching.
Không cần LLM, không tốn quota, phản hồi < 10ms.

Độ chính xác ~80% cho câu đơn giản, còn lại fallback sang LLM.
"""
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

log = logging.getLogger(__name__)


class Intent(str, Enum):
    GREETING        = "greeting"          # Chào hỏi
    PLATFORM_INFO   = "platform_info"     # BookingHealth có gì?
    LIST_SPECIALTIES = "list_specialties" # Danh sách chuyên khoa
    FIND_DOCTOR     = "find_doctor"       # Tìm bác sĩ theo chuyên khoa
    FIND_AFFORDABLE = "find_affordable"   # Bác sĩ phí rẻ
    FIND_NEARBY     = "find_nearby"       # Phòng khám gần
    DOCTOR_BY_NAME  = "doctor_by_name"   # Tìm bác sĩ theo tên
    CHECK_SCHEDULE  = "check_schedule"   # Xem lịch khám trống
    SYMPTOM_ADVICE  = "symptom_advice"   # Tư vấn triệu chứng
    BOOKING_GUIDE   = "booking_guide"    # Hướng dẫn đặt lịch
    UNKNOWN         = "unknown"           # Không xác định → fallback LLM


@dataclass
class ClassifiedIntent:
    intent: Intent
    confidence: float          # 0.0 → 1.0
    specialty: Optional[str] = None
    doctor_name: Optional[str] = None
    max_fee: Optional[int] = None
    location_hint: Optional[str] = None
    symptoms: list = field(default_factory=list)


# ── Specialty keywords mapping ─────────────────────────────────────────────────
SPECIALTY_KEYWORDS = {
    "Răng - Hàm - Mặt": [
        "răng", "răng miệng", "sâu răng", "nhổ răng", "niềng răng",
        "nha khoa", "nha sĩ", "viêm nướu", "hôi miệng", "ê buốt răng", "răng hàm mặt",
    ],
    "Thần kinh": [
        "thần kinh", "đau đầu", "chóng mặt", "đau nửa đầu", "đau đầu",
        "tê tay", "tê chân", "mất ngủ", "động kinh", "đột quỵ",
    ],
    "Tim mạch": [
        "tim", "tim mạch", "huyết áp", "đau ngực", "nhịp tim", "loạn nhịp",
        "tim đập nhanh", "tim đập chậm", "khó thở", "mạch",
    ],
    "Da liễu": [
        "da", "da liễu", "mụn", "nổi mẩn", "dị ứng da", "viêm da",
        "nấm da", "rụng tóc", "bạch biến", "vảy nến", "ghẻ",
    ],
    "Nhi khoa": [
        "nhi", "trẻ em", "trẻ nhỏ", "con nhỏ", "em bé", "sơ sinh",
        "trẻ sốt", "trẻ ho", "tiêm phòng trẻ", "bé", "con tôi",
    ],
    "Sản phụ khoa": [
        "sản khoa", "phụ khoa", "phụ nữ", "mang thai", "kinh nguyệt",
        "đau bụng kinh", "khám thai", "thai sản", "vô sinh", "buồng trứng",
    ],
    "Tai Mũi Họng": [
        "tai mũi họng", "viêm họng", "đau họng", "nghẹt mũi", "sổ mũi",
        "viêm xoang", "ù tai", "đau tai", "điếc", "amidan",
    ],
    "Mắt (Nhãn khoa)": [
        "mắt", "nhãn khoa", "mờ mắt", "đau mắt", "khô mắt",
        "cườm", "cận thị", "viễn thị", "loạn thị", "kính",
    ],
    "Tiêu hóa": [
        "tiêu hóa", "dạ dày", "đau dạ dày", "đau bụng", "buồn nôn", "nôn ói",
        "đầy bụng", "đầy hơi", "ợ hơi", "ợ chua", "khó tiêu", "trào ngược",
        "táo bón", "tiêu chảy", "viêm gan", "đại tràng",
    ],
    "Cơ xương khớp": [
        "xương khớp", "cơ xương", "đau khớp", "đau lưng", "thoát vị",
        "loãng xương", "gút", "viêm khớp", "đau vai", "đau vai gáy", "đau cổ",
    ],
    "Chấn thương chỉnh hình": [
        "chấn thương", "gãy xương", "bong gân", "phẫu thuật xương",
        "chỉnh hình", "thể thao chấn thương",
    ],
    "Tâm thần": [
        "tâm thần", "lo âu", "trầm cảm", "stress", "rối loạn",
        "tâm lý", "hoảng sợ", "ám ảnh", "tâm thần kinh",
    ],
    "Nội tổng quát": [
        "nội tổng quát", "nội khoa", "sức khỏe tổng quát", "khám tổng quát",
        "khám tổng thể", "kiểm tra sức khỏe", "sốt", "cảm cúm",
    ],
    "Phục hồi chức năng": [
        "phục hồi", "vật lý trị liệu", "liệt", "yếu cơ",
        "tai biến phục hồi", "sau phẫu thuật",
    ],
    "Y học cổ truyền": [
        "đông y", "y học cổ truyền", "châm cứu", "bấm huyệt", "thảo dược",
        "xoa bóp", "bốc thuốc",
    ],
}

# ── Pattern matchers ───────────────────────────────────────────────────────────
_GREETING_PATTERNS = re.compile(
    r"^(xin\s+chào|hello|hi|helo|chào|hey|alo|xin\s+hỏi|bắt\s+đầu|bắt\sđầu|chào\s+bạn)",
    re.IGNORECASE,
)

_PLATFORM_PATTERNS = re.compile(
    r"(bookinghealth có gì|hệ thống có gì|bao nhiêu bác\s*sĩ|giới thiệu|"
    r"platform|dịch vụ gì|làm được gì|có thể giúp)",
    re.IGNORECASE,
)

_SPECIALTY_LIST_PATTERNS = re.compile(
    r"(danh\s+sách\s+chuyên\s+khoa|các\s+chuyên\s+khoa|"
    r"có\s+những\s+khoa|liệt\s+kê\s+khoa|chuyên\s+khoa\s+nào|"
    r"có\s+khoa\s+gì|những\s+khoa\s+nào)",
    re.IGNORECASE,
)

_AFFORDABLE_PATTERNS = re.compile(
    r"(rẻ|rẻ\s+nhất|giá\s+thấp|phí\s+thấp|thấp\s+nhất|tiết\s+kiệm|ít\s+tiền|"
    r"chi\s+phí\s+thấp|phí\s+rẻ|giá\s+rẻ|dưới\s+\d|"
    r"không\s+đắt|hợp\s+túi|giá\s+hợp\s+lý|bao\s+nhiêu\s+tiền)",
    re.IGNORECASE,
)

_NEARBY_PATTERNS = re.compile(
    r"(gần\s+(nhà|tôi|đây|vị\s+trí)|phòng\s+khám\s+gần|"
    r"cơ\s+sở\s+gần|bệnh\s+viện\s+gần|gần\s+nhất|"
    r"xung\s+quanh|khu\s+vực\s+tôi)",
    re.IGNORECASE,
)

_SCHEDULE_PATTERNS = re.compile(
    r"(lịch\s+trống|còn\s+lịch|đặt\s+lịch\s+được|"
    r"khám\s+được\s+không|lịch\s+khám|thời\s+gian\s+khám|"
    r"giờ\s+khám|ngày\s+nào\s+khám|còn\s+slot)",
    re.IGNORECASE,
)

_BOOKING_GUIDE_PATTERNS = re.compile(
    r"(đặt\s+lịch\s+như\s+thế\s+nào|cách\s+đặt|hướng\s+dẫn\s+đặt|"
    r"đặt\s+khám\s+thế\s+nào|quy\s+trình\s+đặt|bước\s+đặt)",
    re.IGNORECASE,
)

_SYMPTOM_PATTERNS = re.compile(
    r"(tôi\s+bị|bị\s+đau|triệu\s+chứng|hay\s+bị|"
    r"thường\s+xuyên\s+bị|mắc\s+bệnh|bệnh\s+gì|"
    r"nên\s+khám\s+khoa\s+nào|khoa\s+nào\s+phù\s+hợp|"
    r"nên\s+đi\s+đâu\s+khám)",
    re.IGNORECASE,
)

_DOCTOR_NAME_PATTERNS = re.compile(
    r"(bác\s+sĩ\s+(?:tên\s+)?[A-ZÀ-Ỹa-zà-ỹ]+|"
    r"bs\s+[A-ZÀ-Ỹa-zà-ỹ]+|"
    r"thông\s+tin\s+(?:về\s+)?bác\s+sĩ|"
    r"tìm\s+bác\s+sĩ\s+tên)",
    re.IGNORECASE,
)

_FEE_PATTERNS = re.compile(
    r"dưới\s+(\d[\d.,]*)\s*(?:k|nghìn|ngàn|đồng|vnd|triệu)?",
    re.IGNORECASE,
)


def _extract_fee(text: str) -> Optional[int]:
    """Trích xuất mức phí tối đa từ câu hỏi."""
    m = _FEE_PATTERNS.search(text)
    if not m:
        return None
    raw = m.group(1).replace(",", "").replace(".", "")
    value = int(raw)
    # Nếu value nhỏ (<= 1000) → đơn vị là nghìn (k)
    if value <= 1000:
        value *= 1000
    return value


def _extract_specialty(text: str) -> Optional[str]:
    """Trích xuất chuyên khoa từ câu hỏi.
    
    Sử dụng word-boundary matching để tránh false positive.
    VD: 'bao nhiêu' không match keyword 'nhi'.
    """
    text_lower = text.lower()
    scores = {}

    for specialty, keywords in SPECIALTY_KEYWORDS.items():
        score = 0
        for kw in keywords:
            # Dùng word boundary để tránh match substring sai
            # VD: 'nhi' không match trong 'bao nhiêu'
            pattern = r'(?:^|\s|,|\.)' + re.escape(kw) + r'(?:$|\s|,|\.|\!|\?)'
            if re.search(pattern, text_lower):
                score += 1
        if score:
            scores[specialty] = score

    if not scores:
        return None

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    # Nếu hai chuyên khoa cùng điểm cao nhất -> mơ hồ (nhiều triệu chứng khác nhóm),
    # trả None để fallback sang LLM (suy luận tốt hơn keyword).
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def _extract_doctor_name(text: str) -> Optional[str]:
    """Trích xuất tên bác sĩ từ câu hỏi."""
    # Pattern: "bác sĩ X Y Z" hoặc "bs X Y"
    m = re.search(
        r"(?:bác\s+sĩ|bs)\s+((?:[A-ZÀ-Ỹa-zà-ỹ]+\s*){1,4})",
        text, re.IGNORECASE
    )
    if m:
        name = m.group(1).strip()
        # Loại bỏ các từ không phải tên
        stop_words = {"có", "nào", "tốt", "giỏi", "rẻ", "gần", "của", "chuyên", "khoa", "tên"}
        name_parts = [w for w in name.split() if w.lower() not in stop_words]
        if name_parts:
            return " ".join(name_parts)
    return None


def _extract_location(text: str) -> Optional[str]:
    """Trích xuất địa chỉ từ câu hỏi."""
    m = re.search(
        r"(?:ở|tại|địa\s+chỉ|gần)\s+(.{5,80}?)(?:\s+(?:thì|để|cho|$))",
        text, re.IGNORECASE
    )
    if m:
        return m.group(1).strip()
    return None


def classify(text: str) -> ClassifiedIntent:
    """
    Phân loại ý định từ tin nhắn người dùng.

    Returns:
        ClassifiedIntent với intent, confidence và các entities trích xuất được.
    """
    t = text.strip()

    # ── Greeting ──────────────────────────────────────────────────────────────
    if _GREETING_PATTERNS.search(t) and len(t) < 50:
        return ClassifiedIntent(intent=Intent.GREETING, confidence=0.95)

    # ── Platform info ──────────────────────────────────────────────────────────
    if _PLATFORM_PATTERNS.search(t):
        return ClassifiedIntent(intent=Intent.PLATFORM_INFO, confidence=0.90)

    # ── Booking guide ──────────────────────────────────────────────────────────
    if _BOOKING_GUIDE_PATTERNS.search(t):
        return ClassifiedIntent(intent=Intent.BOOKING_GUIDE, confidence=0.90)

    # ── List specialties ───────────────────────────────────────────────────────
    if _SPECIALTY_LIST_PATTERNS.search(t):
        return ClassifiedIntent(intent=Intent.LIST_SPECIALTIES, confidence=0.90)

    # ── Schedule check ─────────────────────────────────────────────────────────
    if _SCHEDULE_PATTERNS.search(t):
        name = _extract_doctor_name(t)
        return ClassifiedIntent(
            intent=Intent.CHECK_SCHEDULE, confidence=0.80,
            doctor_name=name,
        )

    # ── Find nearby ────────────────────────────────────────────────────────────
    if _NEARBY_PATTERNS.search(t):
        location = _extract_location(t)
        return ClassifiedIntent(
            intent=Intent.FIND_NEARBY, confidence=0.85,
            location_hint=location,
        )

    # ── Doctor by name ─────────────────────────────────────────────────────────
    doctor_name = _extract_doctor_name(t)
    if doctor_name and _DOCTOR_NAME_PATTERNS.search(t):
        # Kiểm tra không phải đang tìm kiếm theo chuyên khoa
        if not _extract_specialty(t):
            return ClassifiedIntent(
                intent=Intent.DOCTOR_BY_NAME, confidence=0.80,
                doctor_name=doctor_name,
            )

    # ── Find affordable ────────────────────────────────────────────────────────
    if _AFFORDABLE_PATTERNS.search(t):
        specialty = _extract_specialty(t)
        max_fee = _extract_fee(t)
        return ClassifiedIntent(
            intent=Intent.FIND_AFFORDABLE, confidence=0.85,
            specialty=specialty,
            max_fee=max_fee,
        )

    # ── Symptom advice ─────────────────────────────────────────────────────────
    if _SYMPTOM_PATTERNS.search(t):
        specialty = _extract_specialty(t)
        return ClassifiedIntent(
            intent=Intent.SYMPTOM_ADVICE, confidence=0.75,
            specialty=specialty,
        )

    # ── Find doctor by specialty ───────────────────────────────────────────────
    specialty = _extract_specialty(t)
    find_doctor_trigger = re.search(
        r"(tìm|tìm kiếm|cho\s+tôi|gợi\s+ý|đề\s+xuất|bác\s+sĩ|khoa|chuyên\s+khoa)",
        t, re.IGNORECASE
    )
    if specialty and find_doctor_trigger:
        return ClassifiedIntent(
            intent=Intent.FIND_DOCTOR, confidence=0.80,
            specialty=specialty,
        )

    # ── Không xác định → fallback LLM ─────────────────────────────────────
    return ClassifiedIntent(intent=Intent.UNKNOWN, confidence=0.0)


def _extract_specialty_from_history(chat_history: List[dict]) -> Optional[str]:
    """
    Trích xuất chuyên khoa gần nhất từ lịch sử hội thoại.
    Quét từ tin nhắn gần nhất trở về trước.
    """
    if not chat_history:
        return None
    # Quét từ cuối lên đầu để lấy specialty gần nhất
    for msg in reversed(chat_history):
        content = msg.get("content", "")
        specialty = _extract_specialty(content)
        if specialty:
            return specialty
    return None


def classify_with_context(
    text: str,
    chat_history: List[dict] = None,
) -> ClassifiedIntent:
    """
    Phân loại ý định có xét ngữ cảnh từ chat_history.
    
    Nếu câu hiện tại không có specialty nhưng chat_history có,
    sẽ kế thừa specialty từ context trước đó.
    """
    result = classify(text)
    
    # Nếu đã xác định được specialty → trả về luôn
    if result.specialty:
        return result
    
    # Nếu intent cần specialty (FIND_AFFORDABLE, FIND_DOCTOR, SYMPTOM_ADVICE)
    # nhưng chưa có → thử lấy từ chat history
    needs_specialty = result.intent in (
        Intent.FIND_AFFORDABLE,
        Intent.FIND_DOCTOR,
        Intent.SYMPTOM_ADVICE,
        Intent.UNKNOWN,
    )
    
    if needs_specialty and chat_history:
        history_specialty = _extract_specialty_from_history(chat_history)
        if history_specialty:
            result.specialty = history_specialty
            log.info(
                "📎 Kế thừa specialty '%s' từ chat history",
                history_specialty,
            )
    
    return result
