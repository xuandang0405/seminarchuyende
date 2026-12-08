# Phạm vi sơ đồ đã chốt: CN02 Tìm đường đến địa điểm.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Dịch vụ hỗ trợ địa lý: các hàm thuần túy tính khoảng cách Haversine, kiểm thực tọa độ, định dạng đơn vị SI và chuyển đổi GeoJSON.

Quy tắc chuẩn:
- Tọa độ ở biên API sử dụng định dạng (vĩ độ latitude, kinh độ longitude).
- GeoJSON trong MongoDB sử dụng định dạng [kinh độ longitude, vĩ độ latitude].
- Đơn vị đo SI: khoảng cách tính bằng mét, thời lượng tính bằng giây.
"""

import math


EARTH_RADIUS_METERS = 6371000.0  # Bán kính trung bình Trái Đất theo chuẩn WGS-84 (mét)


# Hàm này dùng để kiểm tra tọa độ.
def kiem_tra_toa_do(latitude: float, longitude: float) -> None:
    """Kiểm tra tính hợp lệ của dải vĩ độ và kinh độ.

    Báo lỗi:
        ValueError: nếu vĩ độ hoặc kinh độ là None, NaN, vô cực, hoặc vượt ngoài dải tọa độ địa lý.
    """
    if latitude is None or longitude is None:
        raise ValueError("Vĩ độ và kinh độ không được để trống (None).")
    if (
        math.isnan(latitude)
        or math.isnan(longitude)
        or math.isinf(latitude)
        or math.isinf(longitude)
    ):
        raise ValueError("Vĩ độ và kinh độ phải là các số hữu hạn hợp lệ.")
    if not (-90.0 <= latitude <= 90.0):
        raise ValueError(
            f"Vĩ độ phải nằm trong khoảng từ -90 đến 90 độ. Nhận được: {latitude}"
        )
    if not (-180.0 <= longitude <= 180.0):
        raise ValueError(
            f"Kinh độ phải nằm trong khoảng từ -180 đến 180 độ. Nhận được: {longitude}"
        )
    if abs(latitude) < 0.0001 and abs(longitude) < 0.0001:
        raise ValueError("Tọa độ (0, 0) không hợp lệ (tọa độ rỗng/ảo).")


# Hàm này dùng để kiểm tra khung bản đồ.
def kiem_tra_khung_ban_do(
    min_lon: float, min_lat: float, max_lon: float, max_lat: float
) -> None:
    """Kiểm tra tính hợp lệ của khung bao giới hạn bản đồ [min_lon, min_lat, max_lon, max_lat]."""
    kiem_tra_toa_do(min_lat, min_lon)
    kiem_tra_toa_do(max_lat, max_lon)
    if min_lon > max_lon:
        raise ValueError(
            f"Kinh độ nhỏ nhất ({min_lon}) không được lớn hơn kinh độ lớn nhất ({max_lon})."
        )
    if min_lat > max_lat:
        raise ValueError(
            f"Vĩ độ nhỏ nhất ({min_lat}) không được lớn hơn vĩ độ lớn nhất ({max_lat})."
        )


# Hàm này dùng để haversine khoang cach met.
def haversine_khoang_cach_met(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Tính khoảng cách đường chim bay giữa 2 tọa độ GPS tính bằng mét theo công thức Haversine.

    Trả về:
        float: khoảng cách đường chim bay theo đơn vị mét SI (>= 0.0).
    """
    kiem_tra_toa_do(lat1, lon1)
    kiem_tra_toa_do(lat2, lon2)

    # Đường đi tắt: nếu hai tọa độ trùng nhau hoàn toàn
    if lat1 == lat2 and lon1 == lon2:
        return 0.0

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    # Kẹp giá trị đảm bảo độ ổn định số học tránh lỗi làm tròn số thực
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))

    return EARTH_RADIUS_METERS * c


# Hàm này dùng để định dạng khoang cach hiển thị.
def dinh_dang_khoang_cach_hien_thi(meters: float, lang: str = "vi") -> str:
    """Định dạng khoảng cách đường chim bay hoặc khoảng cách lộ trình để hiển thị trên giao diện người dùng.

    - Dưới 1000m: làm tròn số nguyên mét, ví dụ: "450 m"
    - Từ 1000m trở lên: chuyển sang số thực 1 chữ số thập phân kilômét, ví dụ: "1.2 km"
    """
    if meters is None or meters < 0:
        return "0 m"
    if meters < 1000.0:
        return f"{int(round(meters))} m"
    km = meters / 1000.0
    return f"{km:.1f} km"


# Hàm này dùng để định dạng thời lượng hiển thị.
def dinh_dang_thoi_luong_hien_thi(seconds: float, lang: str = "vi") -> str:
    """Định dạng thời gian di chuyển (giây) thành chuỗi hiển thị thân thiện trên giao diện."""
    if seconds is None or seconds <= 0:
        if lang == "vi":
            return "< 1 phút"
        else:
            return "< 1 min"

    minutes = int(round(seconds / 60.0))
    if minutes < 1:
        if lang == "vi":
            return "< 1 phút"
        else:
            return "< 1 min"
    if minutes < 60:
        if lang == "vi":
            return f"{minutes} phút"
        else:
            return f"{minutes} mins"

    hours = minutes // 60
    rem_mins = minutes % 60
    if rem_mins == 0:
        if lang == "vi":
            return f"{hours} giờ"
        else:
            return f"{hours} hrs"
    if lang == "vi":
        return f"{hours} giờ {rem_mins} phút"
    else:
        return f"{hours}h {rem_mins}m"


# Hàm này dùng để tọa độ sang geojson diem.
def toa_do_sang_geojson_diem(latitude: float, longitude: float):
    """Chuyển đổi cặp (vĩ độ, kinh độ) sang cấu trúc chuẩn GeoJSON Point: [kinh độ, vĩ độ]."""
    kiem_tra_toa_do(latitude, longitude)
    return {"type": "Point", "coordinates": [float(longitude), float(latitude)]}


# Hàm này dùng để geojson diem sang tọa độ.
def geojson_diem_sang_toa_do(point_doc):
    """Trích xuất an toàn cặp tọa độ (vĩ độ, kinh độ) từ tài liệu GeoJSON Point.

    Trả về:
        Tuple[float, float]: (vĩ độ latitude, kinh độ longitude)
    """
    if not isinstance(point_doc, dict):
        raise ValueError("Tài liệu GeoJSON không hợp lệ: phải là kiểu dictionary.")
    coords = point_doc.get("coordinates")
    if not isinstance(coords, (list, tuple)) or len(coords) < 2:
        raise ValueError(f"Tọa độ GeoJSON không hợp lệ: {coords}")
    lon, lat = float(coords[0]), float(coords[1])
    kiem_tra_toa_do(lat, lon)
    return lat, lon


# Hàm này dùng để lam tron tọa độ.
def lam_tron_toa_do(lat: float, lon: float, precision: int = 4):
    """Làm tròn lượng tử hóa tọa độ để phục vụ lưu cache lộ trình
    (độ chính xác 4 chữ số thập phân ~ 11.1 mét tại xích đạo)."""
    kiem_tra_toa_do(lat, lon)
    return round(float(lat), precision), round(float(lon), precision)
