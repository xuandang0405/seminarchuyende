# Phạm vi sơ đồ đã chốt: CN01 Khám phá địa điểm trên bản đồ; CN06 Sử dụng tour và bản đồ offline.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Router điều hướng cho cấu hình Bản đồ và siêu dữ liệu công khai.

Đáp ứng Ca sử dụng T01 / Lộ trình SD-MAP-01.
"""

import json

from fastapi import APIRouter, HTTPException, Response
from urllib.parse import urlsplit
from app import chinh_nhanh
from app.core.config import settings
from app.core.paths import FRONTEND_DIST
from app.schemas.map import MapConfigResponse, CoordinateDTO, GPSConfig, MapBoundsDTO

router = APIRouter(prefix="/map", tags=["Map"])
packs_router = APIRouter(prefix="/maps", tags=["Map"])
manifest_file = FRONTEND_DIST / "static/maps/packs/current/manifest.json"


# Hàm này dùng để đọc ngoại tuyến danh muc gói.
def _doc_ngoai_tuyen_danh_muc_goi(response: Response):
    """Đọc tệp kê khai gói bản đồ ngoại tuyến manifest.json."""
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Chưa công bố gói bản đồ.") from exc
    response.headers["Cache-Control"] = "no-cache"
    return manifest


# Hàm này dùng để ngoại tuyến danh muc gói.
@packs_router.get("/offline-manifest", name="offline_manifest")
def ngoai_tuyen_danh_muc_goi(response: Response):
    """Lấy thông tin tệp kê khai gói bản đồ offline."""
    return _doc_ngoai_tuyen_danh_muc_goi(response)


# Hàm này dùng để ngoại tuyến tuy chon.
@packs_router.get("/offline-options", name="offline_options")
def ngoai_tuyen_tuy_chon(response: Response):
    """Lấy danh sách các tùy chọn gói bản đồ offline sẵn có."""
    return {"items": [_doc_ngoai_tuyen_danh_muc_goi(response)]}


# Hàm này dùng để lấy bản đồ cấu hình.
@router.get("/config", response_model=MapConfigResponse, name="get_map_config")
async def lay_ban_do_cau_hinh():
    """Trả về cấu hình bản đồ thời gian chạy cho ứng dụng Web và Mobile PWA.

    Bao gồm: tọa độ tâm mặc định, mức zoom, khung giới hạn Quận 4, nhà cung cấp tile bản đồ và các tính năng hỗ trợ.
    """
    style_url, provider, attribution = (
        settings.MAP_TILE_STYLE_URL,
        settings.MAP_TILE_PROVIDER_NAME,
        settings.MAP_ATTRIBUTION,
    )
    try:
        parsed = urlsplit(style_url.replace("{s}", "0"))
        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and all(f"{{{axis}}}" in style_url for axis in ("x", "y", "z"))
        )
    except Exception:
        valid = False
    if not valid:
        # Cơ chế dự phòng an toàn: nếu style URL không hợp lệ thì chuyển về OpenStreetMap chuẩn
        style_url = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        provider = "OpenStreetMap"
        attribution = "© OpenStreetMap contributors"
    return MapConfigResponse(
        center=CoordinateDTO(
            latitude=settings.MAP_DEFAULT_CENTER_LAT,
            longitude=settings.MAP_DEFAULT_CENTER_LNG,
        ),
        default_zoom=settings.MAP_DEFAULT_ZOOM,
        default_basemap=chinh_nhanh.BAN_DO_MAC_DINH,
        default_poi_radius_m=chinh_nhanh.BAN_KINH_DIEM_MOI_MET,
        web_presence_interval_seconds=chinh_nhanh.CHU_KY_BAO_PHIEN_WEB_GIAY,
        gps=GPSConfig(
            accuracy_m=chinh_nhanh.SAI_SO_GPS_TU_PHAT_MET,
            dwell_seconds=chinh_nhanh.THOI_GIAN_DUNG_TRONG_VUNG_GIAY,
            cooldown_seconds=chinh_nhanh.THOI_GIAN_NGHI_SAU_KHI_NGHE_GIAY,
        ),
        bounds=MapBoundsDTO(
            min_longitude=settings.MAP_BOUNDS_MIN_LNG,
            min_latitude=settings.MAP_BOUNDS_MIN_LAT,
            max_longitude=settings.MAP_BOUNDS_MAX_LNG,
            max_latitude=settings.MAP_BOUNDS_MAX_LAT,
        ),
        tile_provider=provider,
        style_url=style_url,
        attribution=attribution,
        capabilities={
            "supports_offline": False,
            "supports_routing": True,
            "supports_search": True,
            "supports_geofencing": True,
        },
    )
