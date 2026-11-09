# Phạm vi sơ đồ đã chốt: CN09 Đăng ký và theo dõi hồ sơ cơ sở; CN10 Tra cứu các địa điểm thuộc sạp; CN11 Gửi và theo dõi đề xuất nội dung; CN12 Xem thông báo; CN13 Xem thống kê của sạp.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Bộ định tuyến (Router) cho Cổng thông tin Chủ quán ăn (Owner Portal).

O02 / O03 / O04 / O05 / O06 / O07 / O08 / O10 / SD09 / AD09.
"""

from typing import Any, Dict, Optional, Literal
from pydantic import BaseModel, Field, model_validator
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.endpoints.auth import (
    yeu_cau_quyen_chu_sap,
    yeu_cau_admin_hoac_chu_sap_da_duyet,
)
from app.services.owner_service import owner_service
from app.services.analytics_service import analytics_service

router = APIRouter(prefix="/owner", tags=["Store Owner Portal (Chủ quán)"])


class SubmissionCreateRequest(BaseModel):
    action: Literal["create", "update"] = "create"
    poi_id: Optional[str] = None
    payload: Dict[str, Any]
    request_key: Optional[str] = None

    # Hàm này dùng để kiểm tra dữ liệu gửi.
    @model_validator(mode="after")
    def kiem_tra_du_lieu_gui(self):
        from app.schemas.poi import POICreate, POIUpdate

        allowed = {
            "name",
            "description",
            "category",
            "address",
            "location",
            "images",
            "trigger_radius",
            "audio_priority",
        }
        if set(self.payload) - allowed:
            raise ValueError("Chỉ được đề xuất các trường nội dung địa điểm.")
        if self.action == "create":
            schema = POICreate
        else:
            schema = POIUpdate
        self.payload = schema.model_validate(self.payload).model_dump(
            exclude_unset=True, include=allowed
        )
        return self


# Hàm này dùng để lấy hồ sơ đăng ký trang thai.
@router.get("/registration", name="get_registration_status")
async def lay_ho_so_dang_ky_trang_thai(
    current_owner: dict = Depends(yeu_cau_quyen_chu_sap),
):
    """Trường hợp sử dụng O02: Kiểm tra trạng thái xác minh tài khoản chủ quán."""
    reg = await owner_service.lay_ho_so_dang_ky_trang_thai(current_owner["_id"])
    return {
        "user_id": current_owner["_id"],
        "is_poi_owner_verified": current_owner.get("is_poi_owner_verified", False),
        "registration": reg,
    }


# Hàm này dùng để lấy của toi các địa điểm.
@router.get("/pois", name="get_my_pois")
async def lay_cua_toi_cac_dia_diem(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_owner: dict = Depends(yeu_cau_admin_hoac_chu_sap_da_duyet),
):
    """Trường hợp sử dụng O03: Xem danh sách các địa điểm ẩm thực thuộc quyền quản lý."""
    pois = await owner_service.lay_cua_toi_cac_dia_diem(
        owner_id=current_owner["_id"], skip=skip, limit=limit
    )
    return pois


# Hàm này dùng để tạo đề xuất.
@router.post(
    "/submissions", status_code=status.HTTP_201_CREATED, name="create_submission"
)
async def tao_de_xuat(
    req: SubmissionCreateRequest,
    current_owner: dict = Depends(yeu_cau_admin_hoac_chu_sap_da_duyet),
):
    """Trường hợp sử dụng O04, O05: Gửi bản nháp địa điểm hoặc đề xuất chỉnh sửa để Admin duyệt."""
    res = await owner_service.gui_noi_dung(
        owner_id=current_owner["_id"],
        action=req.action,
        payload=req.payload,
        poi_id=req.poi_id,
        request_key=req.request_key,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )
    return res


# Hàm này dùng để liệt kê của toi các đề xuất.
@router.get("/submissions", name="list_my_submissions")
async def liet_ke_cua_toi_cac_de_xuat(
    current_owner: dict = Depends(yeu_cau_admin_hoac_chu_sap_da_duyet),
):
    """Trường hợp sử dụng O06: Xem lịch sử đề xuất và phản hồi góp ý từ Ban quản trị."""
    subs = await owner_service.liet_ke_cua_toi_cac_de_xuat(
        owner_id=current_owner["_id"]
    )
    return subs


# Hàm này dùng để liệt kê của toi các thông báo.
@router.get("/notifications", name="list_my_notifications")
async def liet_ke_cua_toi_cac_thong_bao(
    current_owner: dict = Depends(yeu_cau_quyen_chu_sap),
):
    """Trường hợp sử dụng O07: Xem danh sách thông báo trong hệ thống."""
    notifs = await owner_service.liet_ke_cua_toi_cac_thong_bao(
        owner_id=current_owner["_id"]
    )
    return notifs


# Hàm này dùng để đánh dấu thông báo nhu đọc.
@router.patch("/notifications/{notif_id}/read", name="mark_notification_as_read")
async def danh_dau_thong_bao_nhu_doc(
    notif_id: str, current_owner: dict = Depends(yeu_cau_quyen_chu_sap)
):
    """Trường hợp sử dụng O08: Đánh dấu thông báo đã đọc."""
    success = await owner_service.danh_dau_thong_bao_doc(
        notif_id=notif_id, owner_id=current_owner["_id"]
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Thông báo không tồn tại."
        )
    return {"success": True, "message": "Đã đánh dấu đã đọc."}


# Hàm này dùng để lấy chủ sạp thống kê.
@router.get("/analytics", name="get_owner_analytics")
async def lay_chu_sap_thong_ke(
    current_owner: dict = Depends(yeu_cau_admin_hoac_chu_sap_da_duyet),
):
    """Trường hợp sử dụng O10: Xem số liệu thống kê lượt nghe cho các địa điểm của mình."""
    stats = await analytics_service.lay_bang_thong_ke(
        actor_role=current_owner.get("role", "poi_owner"), actor_id=current_owner["_id"]
    )
    return stats
