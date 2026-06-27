"""
Công cụ phân tích NHẬT KÝ SÀNG LỌC để cải thiện AI.

CÁCH 1 (sửa luật thủ công): xem các ca AI bị chê + tỉ lệ hữu ích theo chuyên khoa
→ biết triệu chứng/chuyên khoa nào hay nhầm để vá keyword trong
   app/services/intent_classifier.py hoặc bản đồ triệu chứng trong prompt.

CÁCH 2 (few-shot): "duyệt" các bản ghi tốt thành mẫu huấn luyện
→ chúng tự được nạp vào system prompt qua app/services/few_shot.py.

Cách dùng:
  python analyze_screening.py                  # báo cáo tổng hợp
  python analyze_screening.py promote 12 15    # duyệt bản ghi id 12, 15 làm mẫu few-shot
  python analyze_screening.py promote-useful   # duyệt TẤT CẢ bản ghi đã chấm hữu ích
  python analyze_screening.py fewshot          # xem trước block few-shot sẽ chèn vào prompt
"""
import sys

from app.db.connection import execute_query, execute_write
from app.db import queries


def report():
    stats = execute_query(queries.SCREENING_STATS, {})[0]
    total = stats["total"] or 0
    rated = stats["rated"] or 0
    useful = stats["useful"] or 0
    not_useful = stats["not_useful"] or 0
    samples = stats["training_samples"] or 0

    print("=== THỐNG KÊ SÀNG LỌC ===")
    print(f"  Tổng lượt sàng lọc      : {total}")
    print(f"  Đã được đánh giá         : {rated}")
    print(f"  → Hữu ích                : {useful}")
    print(f"  → KHÔNG hữu ích          : {not_useful}")
    if rated:
        print(f"  Tỉ lệ hữu ích            : {useful * 100 // rated}%")
    print(f"  Độ tin cậy trung bình    : {stats['avg_confidence']}")
    print(f"  Đã duyệt làm mẫu few-shot: {samples}")

    print("\n=== [CÁCH 1] CA AI BỊ CHÊ (soi để vá keyword / bản đồ triệu chứng) ===")
    neg = execute_query(queries.SCREENING_NEGATIVE, {"limit": 20})
    if not neg:
        print("  (Chưa có ca nào bị chấm 'không hữu ích')")
    for r in neg:
        print(f"  #{r['ma_ban_ghi']} [{r['suggested_specialty'] or '???'}] "
              f"(conf={r['do_tin_cay']}): {r['trieu_chung']}")

    print("\n=== [CÁCH 1] TỈ LỆ HỮU ÍCH THEO CHUYÊN KHOA (chuyên khoa nào hay nhầm) ===")
    by_spec = execute_query(queries.SCREENING_BY_SPECIALTY_FEEDBACK, {})
    if not by_spec:
        print("  (Chưa có dữ liệu đánh giá)")
    for r in by_spec:
        t, u, n = r["total"], r["useful"], r["not_useful"]
        rate = f"{u * 100 // t}%" if t else "-"
        print(f"  {r['specialty']:28} | tổng {t:3} | hữu ích {u:3} | chê {n:3} | đạt {rate}")

    print("\nGợi ý: dùng 'promote-useful' để duyệt các ca hữu ích thành mẫu few-shot.")


def promote(ids):
    ok = 0
    for rid in ids:
        try:
            n = execute_write(queries.PROMOTE_TRAINING_SAMPLE, {"record_id": int(rid)})
            if n:
                ok += 1
                print(f"  Đã duyệt #{rid} làm mẫu huấn luyện.")
            else:
                print(f"  Không tìm thấy #{rid}.")
        except ValueError:
            print(f"  Bỏ qua '{rid}' (không phải số).")
    print(f"Hoàn tất: duyệt {ok}/{len(ids)} bản ghi.")


def promote_useful():
    n = execute_write(queries.PROMOTE_ALL_USEFUL, {})
    print(f"Đã duyệt {n} bản ghi (chấm hữu ích) thành mẫu few-shot.")


def fewshot():
    from app.services.few_shot import get_few_shot_section
    section = get_few_shot_section(force_refresh=True)
    print("=== BLOCK FEW-SHOT SẼ CHÈN VÀO PROMPT ===")
    print(section or "(Chưa có mẫu nào được duyệt — block rỗng, prompt giữ nguyên)")


def main(argv):
    cmd = argv[0] if argv else "report"
    if cmd == "report":
        report()
    elif cmd == "promote":
        if len(argv) < 2:
            print("Cần truyền id: python analyze_screening.py promote 12 15")
            return
        promote(argv[1:])
    elif cmd == "promote-useful":
        promote_useful()
    elif cmd == "fewshot":
        fewshot()
    else:
        print(f"Lệnh không hợp lệ: {cmd}")
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
