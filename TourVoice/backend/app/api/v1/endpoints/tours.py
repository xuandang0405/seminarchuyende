# Phạm vi sơ đồ đã chốt: CN03 Xem tour và lộ trình; CN06 Sử dụng tour và bản đồ offline; CN16 Quản lý tour.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Router cho các endpoint Tuyến Tour Du Lịch (Công khai & Quản trị).

Đáp ứng các ca sử dụng T12 / T13 / C15 / SD14 / AD14.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.endpoints.auth import yeu_cau_quyen_admin
from app.services.tour_service import tour_service

router = APIRouter(prefix="/tours", tags=["Tours"])


class TourCreateRequest(BaseModel):
    code: Optional[str] = None
    name: str = Field(..., min_length=2)
    description: Optional[str] = ""
    localizations: Optional[Dict[str, Any]] = Field(default_factory=dict)
    poi_ids: List[str] = Field(
        ..., min_length=1, description="Danh sách thứ tự các điểm dừng POI"
    )
    price_amount: int = Field(default=0, ge=0)
    price_vnd: Optional[int] = Field(default=None, ge=0)
    currency: str = Field(default="VND")
    is_paid: Optional[bool] = None
    is_purchasable: bool = Field(default=True)
    is_active: bool = Field(default=True)


class TourUpdateRequest(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    localizations: Optional[Dict[str, Any]] = None
    poi_ids: Optional[List[str]] = None
    price_amount: Optional[int] = Field(None, ge=0)
    price_vnd: Optional[int] = Field(None, ge=0)
    currency: Optional[str] = None
    is_paid: Optional[bool] = None
    is_purchasable: Optional[bool] = None
    is_active: Optional[bool] = None
    expected_version: Optional[int] = None


# Hàm này dùng để liệt kê các tour.
@router.get("", name="list_tours")
async def liet_ke_cac_tour(
    skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)
):
    """Ca sử dụng T12: Lấy danh sách các tuyến tour du lịch công khai."""
    return await tour_service.liet_ke_cong_khai_cac_tour(skip=skip, limit=limit)


# Hàm này dùng để lấy tour.
@router.get("/{tour_id}", name="get_tour")
async def lay_tour(tour_id: str, lang: str = Query("vi")):
    """Ca sử dụng T12: Xem thông tin chi tiết một tuyến tour kèm danh sách điểm dừng theo thứ tự."""
    tour = await tour_service.lay_tour_chi_tiet(tour_id=tour_id, lang=lang)
    if not tour:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tour không tồn tại."
        )
    return tour


# Hàm này dùng để tạo tour.
@router.post("", status_code=status.HTTP_201_CREATED, name="create_tour")
async def tao_tour(
    req: TourCreateRequest, current_admin: dict = Depends(yeu_cau_quyen_admin)
):
    """Ca sử dụng C15: Quản trị viên tạo mới một tuyến tour ẩm thực."""
    res = await tour_service.tao_tour(req.model_dump(), created_by=current_admin["_id"])
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )
    return res["tour"]


# Hàm này dùng để cập nhật tour.
@router.patch("/{tour_id}", name="update_tour")
@router.put("/{tour_id}", name="update_tour")
async def cap_nhat_tour(
    tour_id: str,
    req: TourUpdateRequest,
    current_admin: dict = Depends(yeu_cau_quyen_admin),
):
    """Ca sử dụng C15: Quản trị viên cập nhật tour, đổi giá vé hoặc sắp xếp lại thứ tự điểm dừng."""
    data = req.model_dump(exclude_unset=True)
    expected_version = data.pop("expected_version", None)
    res = await tour_service.cap_nhat_tour(tour_id, data, expected_version)
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=res.get("error")
        )
    return res["tour"]


# Hàm này dùng để xóa tour.
@router.delete("/{tour_id}", status_code=status.HTTP_204_NO_CONTENT, name="delete_tour")
async def xoa_tour(tour_id: str, current_admin: dict = Depends(yeu_cau_quyen_admin)):
    """Ca sử dụng C15: Quản trị viên xóa mềm một tuyến tour."""
    success = await tour_service.xoa_tour(tour_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tour không tồn tại."
        )
    return None


from app.schemas.tour import TourPricingUpdateRequest


# Hàm này dùng để cập nhật tour giá bán api.
@router.put("/{tour_id}/pricing", name="update_tour_pricing_endpoint")
async def cap_nhat_tour_gia_ban_api(
    tour_id: str,
    req: TourPricingUpdateRequest,
    current_admin: dict = Depends(yeu_cau_quyen_admin),
):
    """Ca sử dụng C15: Quản trị viên cập nhật chính sách giá vé, trạng thái mở bán và cấu hình xem thử."""
    updated = await tour_service.cap_nhat_gia_ban(tour_id, req)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tour không tồn tại."
        )
    return {
        "success": True,
        "message": "Cập nhật giá và trạng thái mở bán thành công.",
        "tour": updated,
    }


from app.services.offline_package_service import offline_package_service
from app.api.v1.endpoints.auth import lay_tai_khoan_hien_tai
from app.api.v1.endpoints.payments import lay_nguoi_dang_thanh_toan


# Hàm này dùng để tải xuống tour ngoại tuyến gói api.
@router.post("/{tour_id}/offline-pack", name="download_tour_offline_pack_endpoint")
async def tai_xuong_tour_ngoai_tuyen_goi_api(
    tour_id: str,
    language_code: str = Query("vi"),
    current_user: dict = Depends(lay_nguoi_dang_thanh_toan),
):
    """Ca sử dụng F02 / BR-PAY-08: Tải gói bản đồ và âm thanh ngoại tuyến kèm giấy phép điện tử ký HMAC.
    Bắt buộc người dùng phải sở hữu quyền truy cập tour (đã thanh toán vé) mới được phép tải.
    """
    return await offline_package_service.tao_tour_ngoai_tuyen_goi_kem_giay_phep(
        user_id=current_user["_id"], tour_id=tour_id, language_code=language_code
    )
