import pymysql
import random

try:
    conn = pymysql.connect(host='localhost', port=3307, user='root', password='root', db='bookinghealth')
    cursor = conn.cursor(pymysql.cursors.DictCursor)
    
    # 2. Get some users
    cursor.execute("SELECT ma_nguoi_dung FROM nguoi_dung LIMIT 5")
    users = cursor.fetchall()
    user_ids = [u['ma_nguoi_dung'] for u in users]
    
    # 3. Get some specialties
    cursor.execute("SELECT ma_chuyen_khoa, ten_chuyen_khoa FROM chuyen_khoa")
    specialties = cursor.fetchall()
    
    if not specialties:
        print("No specialties found!")
        exit(1)
        
    print(f"Found {len(user_ids)} users and {len(specialties)} specialties.")
    
    # 4. Insert dummy data
    symptoms_list = [
        ("Gần đây tôi hay bị đau đầu, chóng mặt và mờ mắt, nhất là khi ngồi máy tính lâu.", "Thần kinh"),
        ("Tôi bị tức ngực, khó thở khi leo cầu thang, thỉnh thoảng nhịp tim đập rất nhanh.", "Tim mạch"),
        ("Da mặt tôi dạo này nổi rất nhiều mụn đỏ, ngứa và rát khi rửa mặt.", "Da liễu"),
        ("Bé nhà tôi 3 tuổi, bị sốt cao 39 độ liên tục 2 ngày nay, bé bỏ ăn và quấy khóc.", "Nhi khoa"),
        ("Tôi bị đau âm ỉ ở vùng dạ dày sau khi ăn đồ cay nóng, hay bị ợ hơi chua.", "Tiêu hóa"),
        ("Khớp gối của tôi bị sưng và đau nhức mỗi khi trời lạnh, đi lại khó khăn.", "Cơ xương khớp"),
        ("Tôi bị đau rát họng, ho có đờm và sổ mũi liên tục 1 tuần nay chưa khỏi.", "Tai Mũi Họng"),
        ("Mắt tôi dạo này bị cộm, đỏ và chảy nước mắt nhiều khi nhìn màn hình điện thoại.", "Mắt"),
        ("Tôi bị đau bụng kinh dữ dội, chu kỳ không đều trong 3 tháng qua.", "Sản phụ khoa"),
        ("Răng số 8 của tôi bị sâu, dạo này ăn đồ lạnh rất buốt và đau nhức về đêm.", "Răng")
    ]
    
    inserted = 0
    for sym, spec_name in symptoms_list:
        # Find matching specialty
        matched_spec = next((s for s in specialties if spec_name.lower() in str(s['ten_chuyen_khoa']).lower()), None)
        spec_id = matched_spec['ma_chuyen_khoa'] if matched_spec else None
        
        user_id = random.choice(user_ids) if user_ids else None
        
        insert_sql = """
            INSERT INTO nhat_ky_sang_loc (ma_nguoi_dung, ma_chuyen_khoa_de_xuat, trieu_chung) 
            VALUES (%s, %s, %s)
        """
        cursor.execute(insert_sql, (user_id, spec_id, sym))
        inserted += 1
        
    conn.commit()
    print(f"Successfully inserted {inserted} records into nhat_ky_sang_loc.")
    
except Exception as e:
    print("Error:", e)
