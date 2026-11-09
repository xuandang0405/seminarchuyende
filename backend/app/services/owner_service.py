# Phạm vi sơ đồ đã chốt: CN09 Đăng ký và theo dõi hồ sơ cơ sở; CN10 Tra cứu các địa điểm thuộc sạp; CN11 Gửi và theo dõi đề xuất nội dung.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Dịch vụ Cổng thông tin Chủ quán ăn (POI Owner portal):
- O02 / O03 / O04 / O05 / O06 / O07 / O08 / SD09 / AD09
- Bảo vệ chống lỗ hổng IDOR: Chủ quán chỉ được thao tác trên POI, đề xuất và thông báo của chính mình.
"""

from app.db.collections import COLLECTION_POI
from app.repositories.owner_repo import owner_repo
from app.repositories.poi_repo import poi_repo
from app.repositories.auth_repo import auth_repo
from app.repositories.reference_repo import khoa_tham_chieu
from app.services.unit_of_work import thuc_hien_trong_giao_dich


class OwnerService:
    # Hàm này dùng để lấy hồ sơ đăng ký trang thai.
    async def lay_ho_so_dang_ky_trang_thai(self, user_id: str):
        return await owner_repo.lay_ho_so_dang_ky_theo_tai_khoan(user_id)

    # Hàm này dùng để lấy của toi các địa điểm.
    async def lay_cua_toi_cac_dia_diem(
        self, owner_id: str, skip: int = 0, limit: int = 50
    ):
        """Trả về danh sách địa điểm ẩm thực thuộc sở hữu của chủ quán này."""
        return await poi_repo.tim_theo_chu_sap(
            owner_id=owner_id, skip=skip, limit=limit
        )

    # Hàm này dùng để gửi noi đúng.
    async def gui_noi_dung(
        self,
        owner_id: str,
        action: str,  # 'create' hoặc 'update'
        payload,
        poi_id=None,
        request_key=None,
    ):
        """Gửi đề xuất nội dung POI để Quản trị viên xét duyệt."""
        # 1. Xác thực tài khoản chủ quán
        user = await auth_repo.lay_tai_khoan_theo_id(owner_id)
        if not user or not user.get("is_poi_owner_verified", False):
            return {
                "success": False,
                "error": "Tài khoản chủ quán chưa được Admin xác minh. Vui lòng chờ duyệt đăng ký.",
            }

        # Hàm này dùng để ghi nhận.
        async def ghi_nhan(session):
            if action == "update":
                if not poi_id:
                    return {
                        "success": False,
                        "error": "Thiếu poi_id cho thao tác cập nhật.",
                    }
                if not await khoa_tham_chieu(
                    COLLECTION_POI, poi_id, session, owner_id=owner_id
                ):
                    return {
                        "success": False,
                        "error": "Bạn không có quyền chỉnh sửa địa điểm này.",
                    }

            submission = await owner_repo.tao_de_xuat(
                owner_id=owner_id,
                action=action,
                payload=payload,
                poi_id=poi_id if action == "update" else None,
                request_key=request_key,
                session=session,
            )
            return {
                "success": True,
                "submission_id": submission["_id"],
                "status": "pending",
                "message": "Nội dung đã được gửi duyệt tới Ban quản trị.",
            }

        return await thuc_hien_trong_giao_dich(ghi_nhan)

    # Hàm này dùng để liệt kê của toi các đề xuất.
    async def liet_ke_cua_toi_cac_de_xuat(self, owner_id: str):
        return await owner_repo.liet_ke_cac_de_xuat(owner_id=owner_id)

    # Hàm này dùng để liệt kê của toi các thông báo.
    async def liet_ke_cua_toi_cac_thong_bao(self, owner_id: str):
        return await owner_repo.liet_ke_cac_thong_bao(owner_id=owner_id)

    # Hàm này dùng để đánh dấu thông báo đọc.
    async def danh_dau_thong_bao_doc(self, notif_id: str, owner_id: str) -> bool:
        return await owner_repo.danh_dau_thong_bao_doc(notif_id, owner_id)


owner_service = OwnerService()
