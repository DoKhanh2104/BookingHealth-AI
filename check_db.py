import pymysql
try:
    conn = pymysql.connect(host='localhost', port=3307, user='root', password='root', db='bookinghealth')
    cursor = conn.cursor(pymysql.cursors.DictCursor)
    
    cursor.execute("DESCRIBE nhat_ky_sang_loc")
    print("nhat_ky_sang_loc:", cursor.fetchall())
    
    cursor.execute("DESCRIBE nguoi_dung")
    print("nguoi_dung:", cursor.fetchall()[:2])
    
    cursor.execute("DESCRIBE chuyen_khoa")
    print("chuyen_khoa:", cursor.fetchall()[:2])
except Exception as e:
    print("Error:", e)
