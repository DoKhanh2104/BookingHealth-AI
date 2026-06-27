
# Tables: bac_si, nguoi_dung, chuyen_khoa, bac_si_chuyen_khoa,
#         phong_kham, danh_gia_bac_si, lich_lam_viec, lich_su_gia_kham
#         khung_gio, ca_kham_chuan

TOP_DOCTORS_BY_SPECIALTY = """
SELECT
    bs.ma_bac_si          AS doctor_id,
    nd.ho_ten            AS full_name,
    nd.anh_dai_dien       AS avatar,
    GROUP_CONCAT(DISTINCT ck.ten_chuyen_khoa ORDER BY ck.ten_chuyen_khoa SEPARATOR ', ')
                        AS specialties,
    ROUND(AVG(dg.danh_gia), 1)   AS avg_rating,
    COUNT(dg.ma_danh_gia_bac_si) AS review_count,
    pk.ten_phong_kham     AS clinic_name,
    pk.dia_chi           AS clinic_address,
    (
        SELECT 
        ph2.chi_phi_kham
        FROM lich_su_gia_kham ph2
        WHERE ph2.ma_bac_si = bs.ma_bac_si AND ph2.trang_thai = 1
        ORDER BY ph2.ma_lich_su_gia_kham DESC
        LIMIT 1
    )                    AS consultation_fee
FROM bac_si bs
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
LEFT JOIN phong_kham pk ON pk.ma_phong_kham = bs.ma_phong_kham
LEFT JOIN danh_gia_bac_si dg ON dg.ma_bac_si = bs.ma_bac_si
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_bac_si = bs.ma_bac_si
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bsck.ma_chuyen_khoa
WHERE bs.trang_thai_xac_nhan = 1
  AND (
      :specialty IS NULL
      OR bs.ma_bac_si IN (
          SELECT bsck2.ma_bac_si
          FROM bac_si_chuyen_khoa bsck2
          JOIN chuyen_khoa ck2 ON ck2.ma_chuyen_khoa = bsck2.ma_chuyen_khoa
          WHERE LOWER(ck2.ten_chuyen_khoa) LIKE LOWER(CONCAT('%', :specialty, '%'))
      )
  )
GROUP BY bs.ma_bac_si, nd.ho_ten, nd.anh_dai_dien, pk.ten_phong_kham, pk.dia_chi
ORDER BY avg_rating DESC, review_count DESC
LIMIT :limit
"""

NEARBY_CLINICS = """
SELECT
    pk.ma_phong_kham          AS clinic_id,
    pk.ten_phong_kham         AS clinic_name,
    pk.dia_chi               AS address,
    pk.vi_do                 AS latitude,
    pk.kinh_do               AS longitude,
    COUNT(DISTINCT bs.ma_bac_si) AS doctor_count,
    ROUND(
        6371 * ACOS(
            LEAST(1.0, COS(RADIANS(:user_lat)) * COS(RADIANS(pk.vi_do))
            * COS(RADIANS(pk.kinh_do) - RADIANS(:user_lon))
            + SIN(RADIANS(:user_lat)) * SIN(RADIANS(pk.vi_do)))
        ), 2
    ) AS distance_km
FROM phong_kham pk
LEFT JOIN bac_si bs ON bs.ma_phong_kham = pk.ma_phong_kham AND bs.trang_thai_xac_nhan = 1
WHERE pk.vi_do IS NOT NULL AND pk.kinh_do IS NOT NULL
GROUP BY pk.ma_phong_kham
HAVING distance_km <= :radius_km
ORDER BY distance_km ASC
LIMIT :limit
"""

AVAILABLE_SLOTS_BY_DOCTOR = """
SELECT
    llv.ma_lich_lam_viec AS schedule_id,
    nd.ho_ten            AS doctor_name,
    llv.ngay_lam_viec     AS work_date,
    kg.ma_khung_gio       AS slot_id,
    CONCAT(TIME_FORMAT(ckc.thoi_gian_bat_dau, '%H:%i'), ' - ', TIME_FORMAT(ckc.thoi_gian_ket_thuc, '%H:%i')) AS time_slot,
    kg.trang_thai        AS slot_status
FROM lich_lam_viec llv
JOIN bac_si bs ON bs.ma_bac_si = llv.ma_bac_si
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
LEFT JOIN khung_gio kg ON kg.ma_lich_lam_viec = llv.ma_lich_lam_viec
LEFT JOIN ca_kham_chuan ckc ON ckc.ma_ca_kham = kg.ma_ca_kham
WHERE llv.ma_bac_si = :doctor_id
  AND llv.ngay_lam_viec >= CURDATE()
  AND (kg.trang_thai IS NULL OR kg.trang_thai = 0)
ORDER BY llv.ngay_lam_viec, ckc.thoi_gian_bat_dau
LIMIT 20
"""

ALL_SPECIALTIES = """
SELECT
    ck.ma_chuyen_khoa     AS specialty_id,
    ck.ten_chuyen_khoa    AS specialty_name,
    ck.mota             AS description,
    COUNT(DISTINCT bs.ma_bac_si) AS doctor_count
FROM chuyen_khoa ck
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_chuyen_khoa = ck.ma_chuyen_khoa
LEFT JOIN bac_si bs ON bs.ma_bac_si = bsck.ma_bac_si AND bs.trang_thai_xac_nhan = 1
GROUP BY ck.ma_chuyen_khoa, ck.ten_chuyen_khoa, ck.mota
ORDER BY doctor_count DESC
"""

DOCTOR_REVIEWS = """
SELECT
    dg.danh_gia          AS rating,
    dg.binh_luan         AS comment,
    nd.ho_ten            AS patient_name
FROM danh_gia_bac_si dg
LEFT JOIN nguoi_dung nd ON nd.ma_nguoi_dung = dg.ma_nguoi_dung
WHERE dg.ma_bac_si = :doctor_id
ORDER BY dg.ma_danh_gia_bac_si DESC
LIMIT :limit
"""

DOCTOR_DETAIL = """
SELECT
    bs.ma_bac_si          AS doctor_id,
    nd.ho_ten            AS full_name,
    nd.email            AS email,
    nd.so_dien_thoai      AS phone,
    nd.anh_dai_dien       AS avatar,
    bs.tieu_su           AS biography,
    bs.ngay_bat_dau_hanh_nghe AS practice_start,
    GROUP_CONCAT(DISTINCT ck.ten_chuyen_khoa SEPARATOR ', ') AS specialties,
    pk.ten_phong_kham     AS clinic_name,
    pk.dia_chi           AS clinic_address,
    ph.chi_phi_kham       AS consultation_fee,
    ROUND(AVG(dg.danh_gia), 1) AS avg_rating,
    COUNT(dg.ma_danh_gia_bac_si)  AS review_count
FROM bac_si bs
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_bac_si = bs.ma_bac_si
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bsck.ma_chuyen_khoa
LEFT JOIN phong_kham pk ON pk.ma_phong_kham = bs.ma_phong_kham
LEFT JOIN danh_gia_bac_si dg ON dg.ma_bac_si = bs.ma_bac_si
LEFT JOIN lich_su_gia_kham ph ON ph.ma_bac_si = bs.ma_bac_si AND ph.trang_thai = 1
WHERE bs.ma_bac_si = :doctor_id
GROUP BY bs.ma_bac_si
"""

AFFORDABLE_DOCTORS = """
SELECT
    bs.ma_bac_si          AS doctor_id,
    nd.ho_ten            AS full_name,
    nd.anh_dai_dien       AS avatar,
    GROUP_CONCAT(DISTINCT ck.ten_chuyen_khoa SEPARATOR ', ') AS specialties,
    (
        SELECT ph2.chi_phi_kham
        FROM lich_su_gia_kham ph2
        WHERE ph2.ma_bac_si = bs.ma_bac_si AND ph2.trang_thai = 1
        ORDER BY ph2.chi_phi_kham ASC
        LIMIT 1
    )                    AS consultation_fee,
    ROUND(AVG(dg.danh_gia), 1) AS avg_rating,
    COUNT(dg.ma_danh_gia_bac_si) AS review_count,
    pk.ten_phong_kham     AS clinic_name,
    pk.dia_chi           AS clinic_address
FROM bac_si bs
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_bac_si = bs.ma_bac_si
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bsck.ma_chuyen_khoa
LEFT JOIN phong_kham pk ON pk.ma_phong_kham = bs.ma_phong_kham
LEFT JOIN danh_gia_bac_si dg ON dg.ma_bac_si = bs.ma_bac_si
WHERE bs.trang_thai_xac_nhan = 1
  AND (
      :specialty IS NULL
      OR bs.ma_bac_si IN (
          SELECT bsck2.ma_bac_si
          FROM bac_si_chuyen_khoa bsck2
          JOIN chuyen_khoa ck2 ON ck2.ma_chuyen_khoa = bsck2.ma_chuyen_khoa
          WHERE LOWER(ck2.ten_chuyen_khoa) LIKE LOWER(CONCAT('%', :specialty, '%'))
      )
  )
GROUP BY bs.ma_bac_si, nd.ho_ten, nd.anh_dai_dien, pk.ten_phong_kham, pk.dia_chi
HAVING consultation_fee IS NOT NULL
ORDER BY consultation_fee ASC, avg_rating DESC
LIMIT :limit
"""

#  Tìm bác sĩ theo tên (tìm kiếm gần đúng)
SEARCH_DOCTOR_BY_NAME = """
SELECT
    bs.ma_bac_si          AS doctor_id,
    nd.ho_ten            AS full_name,
    nd.so_dien_thoai      AS phone,
    bs.tieu_su           AS biography,
    GROUP_CONCAT(DISTINCT ck.ten_chuyen_khoa SEPARATOR ', ') AS specialties,
    ROUND(AVG(dg.danh_gia), 1) AS avg_rating,
    COUNT(dg.ma_danh_gia_bac_si) AS review_count,
    pk.ten_phong_kham     AS clinic_name,
    pk.dia_chi           AS clinic_address,
    (
        SELECT ph2.chi_phi_kham
        FROM lich_su_gia_kham ph2
        WHERE ph2.ma_bac_si = bs.ma_bac_si AND ph2.trang_thai = 1
        ORDER BY ph2.ma_lich_su_gia_kham DESC
        LIMIT 1
    )                    AS consultation_fee
FROM bac_si bs
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_bac_si = bs.ma_bac_si
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bsck.ma_chuyen_khoa
LEFT JOIN phong_kham pk ON pk.ma_phong_kham = bs.ma_phong_kham
LEFT JOIN danh_gia_bac_si dg ON dg.ma_bac_si = bs.ma_bac_si
WHERE bs.trang_thai_xac_nhan = 1
  AND LOWER(nd.ho_ten) LIKE LOWER(CONCAT('%', :name, '%'))
GROUP BY bs.ma_bac_si, nd.ho_ten, nd.so_dien_thoai, bs.tieu_su, pk.ten_phong_kham, pk.dia_chi
LIMIT :limit
"""

# Thống kê tổng quan hệ thống 
SYSTEM_STATS = """
SELECT
    (SELECT COUNT(*) FROM bac_si WHERE trang_thai_xac_nhan = 1) AS total_doctors,
    (SELECT COUNT(*) FROM phong_kham) AS total_clinics,
    (SELECT COUNT(*) FROM chuyen_khoa) AS total_specialties,
    (SELECT COUNT(*) FROM lich_hen) AS total_appointments
"""


# Bác sĩ theo TÊN PHÒNG KHÁM (lọc thêm theo chuyên khoa nếu có)
DOCTORS_BY_CLINIC = """
SELECT
    bs.ma_bac_si          AS doctor_id,
    nd.ho_ten             AS full_name,
    nd.anh_dai_dien       AS avatar,
    GROUP_CONCAT(DISTINCT ck.ten_chuyen_khoa ORDER BY ck.ten_chuyen_khoa SEPARATOR ', ')
                          AS specialties,
    ROUND(AVG(dg.danh_gia), 1)   AS avg_rating,
    COUNT(dg.ma_danh_gia_bac_si) AS review_count,
    pk.ten_phong_kham     AS clinic_name,
    pk.dia_chi            AS clinic_address,
    (
        SELECT ph2.chi_phi_kham
        FROM lich_su_gia_kham ph2
        WHERE ph2.ma_bac_si = bs.ma_bac_si AND ph2.trang_thai = 1
        ORDER BY ph2.ma_lich_su_gia_kham DESC
        LIMIT 1
    )                     AS consultation_fee
FROM bac_si bs
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
JOIN phong_kham pk ON pk.ma_phong_kham = bs.ma_phong_kham
LEFT JOIN danh_gia_bac_si dg ON dg.ma_bac_si = bs.ma_bac_si
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_bac_si = bs.ma_bac_si
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bsck.ma_chuyen_khoa
WHERE bs.trang_thai_xac_nhan = 1
  AND LOWER(pk.ten_phong_kham) LIKE LOWER(CONCAT('%', :clinic, '%'))
  AND (
      :specialty IS NULL
      OR bs.ma_bac_si IN (
          SELECT bsck2.ma_bac_si
          FROM bac_si_chuyen_khoa bsck2
          JOIN chuyen_khoa ck2 ON ck2.ma_chuyen_khoa = bsck2.ma_chuyen_khoa
          WHERE LOWER(ck2.ten_chuyen_khoa) LIKE LOWER(CONCAT('%', :specialty, '%'))
      )
  )
GROUP BY bs.ma_bac_si, nd.ho_ten, nd.anh_dai_dien, pk.ten_phong_kham, pk.dia_chi
ORDER BY avg_rating DESC, review_count DESC
LIMIT :limit
"""


# Bác sĩ theo CHUYÊN KHOA, GẦN vị trí bệnh nhân nhất lọc chuyên khoa.
NEARBY_DOCTORS_BY_SPECIALTY = """
SELECT
    bs.ma_bac_si          AS doctor_id,
    nd.ho_ten             AS full_name,
    nd.anh_dai_dien       AS avatar,
    GROUP_CONCAT(DISTINCT ck.ten_chuyen_khoa ORDER BY ck.ten_chuyen_khoa SEPARATOR ', ')
                          AS specialties,
    ROUND(AVG(dg.danh_gia), 1)   AS avg_rating,
    COUNT(dg.ma_danh_gia_bac_si) AS review_count,
    pk.ten_phong_kham     AS clinic_name,
    pk.dia_chi            AS clinic_address,
    ROUND(
        6371 * ACOS(
            LEAST(1.0, COS(RADIANS(:user_lat)) * COS(RADIANS(pk.vi_do))
            * COS(RADIANS(pk.kinh_do) - RADIANS(:user_lon))
            + SIN(RADIANS(:user_lat)) * SIN(RADIANS(pk.vi_do)))
        ), 2
    ) AS distance_km,
    (
        SELECT ph2.chi_phi_kham
        FROM lich_su_gia_kham ph2
        WHERE ph2.ma_bac_si = bs.ma_bac_si AND ph2.trang_thai = 1
        ORDER BY ph2.ma_lich_su_gia_kham DESC
        LIMIT 1
    )                     AS consultation_fee
FROM bac_si bs
JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bs.ma_nguoi_dung
JOIN phong_kham pk ON pk.ma_phong_kham = bs.ma_phong_kham
LEFT JOIN danh_gia_bac_si dg ON dg.ma_bac_si = bs.ma_bac_si
LEFT JOIN bac_si_chuyen_khoa bsck ON bsck.ma_bac_si = bs.ma_bac_si
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bsck.ma_chuyen_khoa
WHERE bs.trang_thai_xac_nhan = 1
  AND pk.vi_do IS NOT NULL AND pk.kinh_do IS NOT NULL
  AND bs.ma_bac_si IN (
      SELECT bsck2.ma_bac_si
      FROM bac_si_chuyen_khoa bsck2
      JOIN chuyen_khoa ck2 ON ck2.ma_chuyen_khoa = bsck2.ma_chuyen_khoa
      WHERE LOWER(ck2.ten_chuyen_khoa) LIKE LOWER(CONCAT('%', :specialty, '%'))
  )
GROUP BY bs.ma_bac_si, nd.ho_ten, nd.anh_dai_dien,
         pk.ten_phong_kham, pk.dia_chi, pk.vi_do, pk.kinh_do
HAVING distance_km <= :radius_km
ORDER BY distance_km ASC, avg_rating DESC
LIMIT :limit
"""


#  Nhật ký sàng lọc AI (nhat_ky_sang_loc)
SPECIALTY_ID_BY_NAME = """
SELECT ck.ma_chuyen_khoa AS specialty_id
FROM chuyen_khoa ck
WHERE LOWER(ck.ten_chuyen_khoa) LIKE LOWER(CONCAT('%', :specialty, '%'))
ORDER BY CHAR_LENGTH(ck.ten_chuyen_khoa) ASC
LIMIT 1
"""

# Ghi 1 lượt sàng lọc: triệu chứng → chuyên khoa AI đề xuất + câu trả lời + độ tin cậy.
INSERT_SCREENING_LOG = """
INSERT INTO nhat_ky_sang_loc
    (ma_nguoi_dung, ma_chuyen_khoa_de_xuat, trieu_chung,
     cau_tra_loiai, do_tin_cay, thoi_gian_sang_loc, dung_lam_mau_huan_luyen)
VALUES
    (:user_id, :specialty_id, :symptom,
     :answer, :confidence, NOW(6), 0)
"""

# Cập nhật đánh giá hữu ích của người dùng (1 = hữu ích, 0 = không) cho 1 bản ghi.
UPDATE_SCREENING_FEEDBACK = """
UPDATE nhat_ky_sang_loc
SET phan_hoi_huu_ich = :useful
WHERE ma_ban_ghi = :record_id
"""

# Phân tích sàng lọc để cải thiện AI 
SCREENING_STATS = """
SELECT
    COUNT(*)                                                   AS total,
    SUM(CASE WHEN phan_hoi_huu_ich IS NOT NULL THEN 1 ELSE 0 END) AS rated,
    SUM(CASE WHEN phan_hoi_huu_ich = 1 THEN 1 ELSE 0 END)      AS useful,
    SUM(CASE WHEN phan_hoi_huu_ich = 0 THEN 1 ELSE 0 END)      AS not_useful,
    SUM(CASE WHEN dung_lam_mau_huan_luyen = 1 THEN 1 ELSE 0 END) AS training_samples,
    ROUND(AVG(do_tin_cay), 1)                                  AS avg_confidence
FROM nhat_ky_sang_loc
"""

# CÁCH 1: các ca AI bị chê (không hữu ích) — soi để vá keyword / bản đồ triệu chứng.
SCREENING_NEGATIVE = """
SELECT s.ma_ban_ghi, s.trieu_chung,
       ck.ten_chuyen_khoa AS suggested_specialty,
       s.do_tin_cay, s.thoi_gian_sang_loc
FROM nhat_ky_sang_loc s
LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = s.ma_chuyen_khoa_de_xuat
WHERE s.phan_hoi_huu_ich = 0
ORDER BY s.thoi_gian_sang_loc DESC
LIMIT :limit
"""

# CÁCH 1: tỉ lệ hữu ích theo chuyên khoa — chuyên khoa nào hay bị nhầm nhất.
SCREENING_BY_SPECIALTY_FEEDBACK = """
SELECT ck.ten_chuyen_khoa AS specialty,
       COUNT(*) AS total,
       SUM(CASE WHEN s.phan_hoi_huu_ich = 1 THEN 1 ELSE 0 END) AS useful,
       SUM(CASE WHEN s.phan_hoi_huu_ich = 0 THEN 1 ELSE 0 END) AS not_useful
FROM nhat_ky_sang_loc s
JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = s.ma_chuyen_khoa_de_xuat
WHERE s.phan_hoi_huu_ich IS NOT NULL
GROUP BY ck.ma_chuyen_khoa, ck.ten_chuyen_khoa
ORDER BY not_useful DESC, total DESC
"""

# CÁCH 2: lấy các cặp (triệu chứng → chuyên khoa) ĐÃ DUYỆT + hữu ích làm few-shot.
SCREENING_TRAINING_SAMPLES = """
SELECT s.trieu_chung, ck.ten_chuyen_khoa
FROM nhat_ky_sang_loc s
JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = s.ma_chuyen_khoa_de_xuat
WHERE s.dung_lam_mau_huan_luyen = 1
  AND s.phan_hoi_huu_ich = 1
  AND s.trieu_chung IS NOT NULL
ORDER BY s.thoi_gian_sang_loc DESC
LIMIT :limit
"""

# Duyệt 1 bản ghi thành mẫu huấn luyện (đưa vào few-shot).
PROMOTE_TRAINING_SAMPLE = """
UPDATE nhat_ky_sang_loc
SET dung_lam_mau_huan_luyen = 1
WHERE ma_ban_ghi = :record_id
"""

# Duyệt hàng loạt: mọi bản ghi được chấm hữu ích nhưng chưa được duyệt.
PROMOTE_ALL_USEFUL = """
UPDATE nhat_ky_sang_loc
SET dung_lam_mau_huan_luyen = 1
WHERE phan_hoi_huu_ich = 1 AND dung_lam_mau_huan_luyen = 0
"""


