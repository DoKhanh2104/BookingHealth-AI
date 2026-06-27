"""
CÁCH 2 — Few-shot learning trong prompt (in-context learning).

Lấy các cặp (triệu chứng → chuyên khoa) đã được DUYỆT (dung_lam_mau_huan_luyen=1)
và người dùng chấm HỮU ÍCH (phan_hoi_huu_ich=1), định dạng thành các ví dụ mẫu
rồi chèn vào system prompt. Model "học qua ví dụ" mỗi lần gọi — KHÔNG train lại,
KHÔNG đụng tới trọng số.

Có cache TTL để không truy vấn DB mỗi lượt chat.
"""
import logging
import time
from typing import List, Tuple

from app.db.connection import execute_query
from app.db import queries

log = logging.getLogger(__name__)

_CACHE_TTL = 300        # giây — làm mới mỗi 5 phút (mẫu mới duyệt sẽ tự vào prompt)
_MAX_EXAMPLES = 8       # giới hạn số ví dụ để prompt không phình to
_cache = {"loaded_at": 0.0, "section": ""}


def _load_examples(limit: int) -> List[Tuple[str, str]]:
    """Lấy + khử trùng các cặp (triệu chứng, chuyên khoa) đã duyệt."""
    rows = execute_query(queries.SCREENING_TRAINING_SAMPLES, {"limit": limit})
    seen = set()
    out: List[Tuple[str, str]] = []
    for r in rows:
        sym = (r.get("trieu_chung") or "").strip()
        spec = (r.get("ten_chuyen_khoa") or "").strip()
        key = sym.lower()
        if not sym or not spec or key in seen:
            continue
        seen.add(key)
        out.append((sym, spec))
    return out


def get_few_shot_section(force_refresh: bool = False) -> str:
    """Trả về block ví dụ few-shot (header + bullets) để chèn vào system prompt.

    Rỗng nếu chưa có mẫu nào được duyệt → prompt giữ nguyên như cũ.
    Lỗi DB được nuốt, trả về cache cũ (hoặc rỗng) để không làm hỏng chat.
    """
    now = time.time()
    if not force_refresh and (now - _cache["loaded_at"]) < _CACHE_TTL:
        return _cache["section"]

    try:
        examples = _load_examples(_MAX_EXAMPLES)
        if examples:
            lines = [
                "## Ví dụ THỰC TẾ đã được người dùng xác nhận HỮU ÍCH (học theo các mẫu này):",
                "Khi gặp triệu chứng tương tự, hãy gợi ý đúng chuyên khoa như dưới đây:",
            ]
            for sym, spec in examples:
                lines.append(f'- Triệu chứng: "{sym}" → Chuyên khoa: **{spec}**')
            section = "\n".join(lines) + "\n"
        else:
            section = ""
        _cache["section"] = section
        _cache["loaded_at"] = now
        log.info("Few-shot: nạp %d ví dụ đã duyệt vào prompt", len(examples))
        return section
    except Exception as e:
        log.warning("Không nạp được few-shot examples: %s", e)
        return _cache.get("section", "")
