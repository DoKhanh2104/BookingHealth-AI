"""
Ghi NHẬT KÝ SÀNG LỌC (bảng nhat_ky_sang_loc) cho mỗi lượt AI tư vấn.

Mục đích:
- Lưu vết: triệu chứng người dùng → chuyên khoa AI đề xuất → câu trả lời + độ tin cậy.
- Thu thập dữ liệu để sau này CẢI THIỆN AI (few-shot prompt / fine-tune / đánh giá chất lượng).

Nguyên tắc BẮT BUỘC: việc ghi log KHÔNG bao giờ được làm hỏng luồng chat.
Mọi lỗi đều được nuốt (swallow) và chỉ ghi cảnh báo.
"""
import logging
from typing import Optional

from app.db.connection import execute_query, execute_write
from app.db import queries
from app.tools.doctor_search import _normalize_specialty

log = logging.getLogger(__name__)

# Giới hạn độ dài theo schema cột để tránh lỗi "data too long".
_SYMPTOM_MAXLEN = 255      # trieu_chung   varchar(255)
_ANSWER_MAXLEN = 2000      # cau_tra_loiai varchar(2000)


def _specialty_name_to_id(specialty: Optional[str]) -> Optional[int]:
    """Tra id chuyên khoa từ TÊN (vì cột ma_chuyen_khoa_de_xuat là FK bigint)."""
    if not specialty:
        return None
    try:
        rows = execute_query(
            queries.SPECIALTY_ID_BY_NAME,
            {"specialty": _normalize_specialty(specialty)},
        )
        return int(rows[0]["specialty_id"]) if rows else None
    except Exception as e:
        log.warning("Không tra được id chuyên khoa '%s': %s", specialty, e)
        return None


def log_screening(
    question: str,
    answer: str,
    specialty: Optional[str] = None,
    confidence: Optional[float] = None,
    user_id: Optional[int] = None,
) -> Optional[int]:
    """Ghi 1 dòng nhật ký sàng lọc.

    Trả về `ma_ban_ghi` (id bản ghi) nếu thành công — để frontend gửi kèm khi
    người dùng đánh giá hữu ích. Trả None nếu ghi thất bại (không raise).

    Args:
        question: Câu hỏi / triệu chứng người dùng nhập.
        answer: Câu trả lời AI sinh ra.
        specialty: Tên chuyên khoa AI đề xuất (có thể None).
        confidence: Độ tin cậy 0.0–1.0 (sẽ quy thành phần trăm 0–100).
        user_id: Id người dùng đăng nhập (None nếu ẩn danh).
    """
    try:
        specialty_id = _specialty_name_to_id(specialty)
        # confidence (0.0–1.0) → int phần trăm 0–100 cho cột do_tin_cay (int).
        conf_int = int(round(confidence * 100)) if confidence is not None else None

        record_id = execute_write(
            queries.INSERT_SCREENING_LOG,
            {
                "user_id": user_id,
                "specialty_id": specialty_id,
                "symptom": (question or "")[:_SYMPTOM_MAXLEN],
                "answer": (answer or "")[:_ANSWER_MAXLEN],
                "confidence": conf_int,
            },
        )
        log.info(
            "Ghi nhật ký sàng lọc #%s (specialty_id=%s, conf=%s)",
            record_id, specialty_id, conf_int,
        )
        return record_id
    except Exception as e:
        log.warning("Ghi nhật ký sàng lọc thất bại: %s", e)
        return None


def record_feedback(record_id: int, useful: int) -> bool:
    """Cập nhật đánh giá hữu ích của người dùng cho 1 bản ghi sàng lọc.

    Args:
        record_id: ma_ban_ghi của bản ghi cần đánh giá.
        useful: 1 = hữu ích, 0 = không hữu ích.

    Returns:
        True nếu cập nhật được (đúng 1 bản ghi tồn tại), False nếu không.
    """
    try:
        affected = execute_write(
            queries.UPDATE_SCREENING_FEEDBACK,
            {"record_id": record_id, "useful": 1 if useful else 0},
        )
        return bool(affected)
    except Exception as e:
        log.warning("Cập nhật phản hồi sàng lọc #%s thất bại: %s", record_id, e)
        return False
