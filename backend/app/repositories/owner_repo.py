# Phạm vi sơ đồ đã chốt: CN09 Đăng ký và theo dõi hồ sơ cơ sở; CN12 Xem thông báo; CN18 Xét duyệt hồ sơ chủ sạp; CN19 Xét duyệt đề xuất nội dung; CN23 Tra cứu nhật ký thao tác.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Repository for Owner operations:
- poi_owner_registrations
- poi_submissions
- owner_notifications
"""

from typing import Any, Dict
from datetime import datetime, timezone
import uuid

from app.repositories.base import BaseRepository
from app.db.collections import (
    COLLECTION_POI_OWNER_REGISTRATIONS,
    COLLECTION_POI_SUBMISSIONS,
    COLLECTION_OWNER_NOTIFICATIONS,
    COLLECTION_ADMIN_USERS,
)


class OwnerRepository(BaseRepository):
    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(self):
        super().__init__(COLLECTION_POI_OWNER_REGISTRATIONS)

    # Hàm này dùng để các đề xuất bang.
    @property
    def cac_de_xuat_bang(self):
        return self.db[COLLECTION_POI_SUBMISSIONS]

    # Hàm này dùng để các thông báo bang.
    @property
    def cac_thong_bao_bang(self):
        return self.db[COLLECTION_OWNER_NOTIFICATIONS]

    # Hàm này dùng để các tài khoản bang.
    @property
    def cac_tai_khoan_bang(self):
        return self.db[COLLECTION_ADMIN_USERS]

    # =========================================================================
    # REGISTRATIONS (poi_owner_registrations)
    # =========================================================================

    # Hàm này dùng để tạo hồ sơ đăng ký.
    async def tao_ho_so_dang_ky(self, user_id: str, business_name: str):
        now = datetime.now(timezone.utc)
        doc = {
            "_id": f"reg_{uuid.uuid4().hex[:12]}",
            "user_id": user_id,
            "business_name": business_name,
            "status": "pending",
            "admin_note": None,
            "reviewed_by": None,
            "submitted_at": now,
            "reviewed_at": None,
            "version": 1,
        }
        await self.collection.insert_one(doc)
        return doc

    # Hàm này dùng để lấy hồ sơ đăng ký theo tài khoản.
    async def lay_ho_so_dang_ky_theo_tai_khoan(self, user_id: str):
        return await self.collection.find_one({"user_id": user_id})

    # Hàm này dùng để liệt kê chờ xử lý các hồ sơ đăng ký.
    async def liet_ke_cho_xu_ly_cac_ho_so_dang_ky(self, skip: int = 0, limit: int = 50):
        cursor = (
            self.collection.find({"status": "pending"})
            .skip(skip)
            .limit(limit)
            .sort("submitted_at", -1)
        )
        return await cursor.to_list(length=limit)

    # Hàm này dùng để duyệt hoặc từ chối hồ sơ đăng ký chủ sạp.
    async def xet_duyet_ho_so_dang_ky(
        self,
        registration_id: str,
        status: str,
        admin_id: str,
        admin_note=None,
        expected_version=None,
        session=None,
    ):
        now = datetime.now(timezone.utc)
        query: Dict[str, Any] = {"_id": registration_id, "status": "pending"}
        if expected_version is not None:
            query["version"] = expected_version

        updated = await self.collection.find_one_and_update(
            query,
            {
                "$set": {
                    "status": status,
                    "admin_note": admin_note,
                    "reviewed_by": admin_id,
                    "reviewed_at": now,
                },
                "$inc": {"version": 1},
            },
            return_document=True,
            **({"session": session} if session else {}),
        )

        if updated and status == "approved":
            # Set is_poi_owner_verified = True in admin_users
            await self.cac_tai_khoan_bang.update_one(
                {"_id": updated["user_id"]},
                {"$set": {"is_poi_owner_verified": True, "updated_at": now}},
                **({"session": session} if session else {}),
            )

        return updated

    # =========================================================================
    # SUBMISSIONS (poi_submissions)
    # =========================================================================

    # Hàm này dùng để tạo đề xuất.
    async def tao_de_xuat(
        self,
        owner_id: str,
        action: str,
        payload,
        poi_id=None,
        request_key=None,
        session=None,
    ):
        now = datetime.now(timezone.utc)
        doc = {
            "_id": f"sub_{uuid.uuid4().hex[:12]}",
            "owner_id": owner_id,
            "poi_id": poi_id,
            "action": action,
            "payload": payload,
            "status": "pending",
            "admin_note": None,
            "reviewed_by": None,
            "created_at": now,
            "reviewed_at": None,
            "version": 1,
            "request_key": request_key,
        }
        await self.cac_de_xuat_bang.insert_one(
            doc, **({"session": session} if session is not None else {})
        )
        return doc

    # Hàm này dùng để liệt kê các đề xuất.
    async def liet_ke_cac_de_xuat(
        self, owner_id=None, status=None, skip: int = 0, limit: int = 50
    ):
        query: Dict[str, Any] = {}
        if owner_id:
            query["owner_id"] = owner_id
        if status:
            query["status"] = status
        cursor = (
            self.cac_de_xuat_bang.find(query)
            .skip(skip)
            .limit(limit)
            .sort("created_at", -1)
        )
        return await cursor.to_list(length=limit)

    # Hàm này dùng để lấy đề xuất.
    async def lay_de_xuat(self, submission_id: str, session=None):
        return await self.cac_de_xuat_bang.find_one(
            {"_id": submission_id}, **({"session": session} if session else {})
        )

    # Hàm này dùng để xét duyệt đề xuất.
    async def xet_duyet_de_xuat(
        self,
        submission_id: str,
        status: str,
        admin_id: str,
        admin_note=None,
        expected_version=None,
        session=None,
    ):
        now = datetime.now(timezone.utc)
        query: Dict[str, Any] = {"_id": submission_id, "status": "pending"}
        if expected_version is not None:
            query["version"] = expected_version

        return await self.cac_de_xuat_bang.find_one_and_update(
            query,
            {
                "$set": {
                    "status": status,
                    "admin_note": admin_note,
                    "reviewed_by": admin_id,
                    "reviewed_at": now,
                },
                "$inc": {"version": 1},
            },
            return_document=True,
            **({"session": session} if session else {}),
        )

    # =========================================================================
    # NOTIFICATIONS (owner_notifications)
    # =========================================================================

    # Hàm này dùng để tạo thông báo.
    async def tao_thong_bao(
        self,
        owner_id: str,
        type: str,
        message: str,
        submission_id=None,
        registration_id=None,
        session=None,
    ):
        now = datetime.now(timezone.utc)
        doc = {
            "_id": f"notif_{uuid.uuid4().hex[:12]}",
            "owner_id": owner_id,
            "submission_id": submission_id,
            "registration_id": registration_id,
            "type": type,
            "message": message,
            "is_read": False,
            "created_at": now,
        }
        await self.cac_thong_bao_bang.insert_one(
            doc, **({"session": session} if session else {})
        )
        return doc

    # Hàm này dùng để liệt kê các thông báo.
    async def liet_ke_cac_thong_bao(
        self, owner_id: str, skip: int = 0, limit: int = 50
    ):
        cursor = (
            self.cac_thong_bao_bang.find({"owner_id": owner_id})
            .skip(skip)
            .limit(limit)
            .sort("created_at", -1)
        )
        return await cursor.to_list(length=limit)

    # Hàm này dùng để đánh dấu thông báo đọc.
    async def danh_dau_thong_bao_doc(self, notif_id: str, owner_id: str) -> bool:
        res = await self.cac_thong_bao_bang.update_one(
            {"_id": notif_id, "owner_id": owner_id}, {"$set": {"is_read": True}}
        )
        return res.modified_count > 0


owner_repo = OwnerRepository()
