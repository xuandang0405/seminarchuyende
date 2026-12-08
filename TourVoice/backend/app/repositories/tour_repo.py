# Phạm vi sơ đồ đã chốt: CN16 Quản lý tour.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Kho lưu trữ (Repository) cho bộ sưu tập tours (Tuyến tham quan ẩm thực).

BẤT BIẾN QUAN TRỌNG:
- Sử dụng COLLECTION_TOURS ("tours").
- Duy trì danh sách có thứ tự của các poi_ids.
- Khóa lạc quan (optimistic locking) qua trường 'version'.
"""

from typing import Any, Dict
from datetime import datetime, timezone
from app.repositories.base import (
    BaseRepository,
    tao_dieu_kien_tim_id,
    chuyen_ban_ghi_mongo,
)
from app.db.collections import COLLECTION_TOURS


class TourRepository(BaseRepository):
    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(self):
        super().__init__(COLLECTION_TOURS)

    # Hàm này dùng để liệt kê công khai các tour.
    async def liet_ke_cong_khai_cac_tour(self, skip: int = 0, limit: int = 50):
        cursor = (
            self.collection.find(
                {
                    "is_active": True,
                    "deleted_at": None,
                }
            )
            .skip(skip)
            .limit(limit)
            .sort("created_at", -1)
        )
        items = await cursor.to_list(length=limit)
        ket_qua_1 = []
        for phan_tu_2 in items:
            ket_qua_1.append(chuyen_ban_ghi_mongo(phan_tu_2))
        return ket_qua_1

    # Hàm này dùng để lấy tour công khai.
    async def lay_tour_cong_khai(self, tour_id: str):
        query = tao_dieu_kien_tim_id(tour_id)
        query["is_active"] = True
        query["deleted_at"] = None
        doc = await self.collection.find_one(query)
        return chuyen_ban_ghi_mongo(doc)

    # Hàm này dùng để tìm theo id.
    async def tim_theo_id(self, tour_id: str):
        return await self.lay_theo_id(tour_id)

    # Hàm này dùng để tạo tour.
    async def tao_tour(self, doc, session=None):
        now = datetime.now(timezone.utc)
        doc.setdefault("version", 1)
        doc.setdefault("is_active", True)
        doc.setdefault("created_at", now)
        doc.setdefault("updated_at", now)
        doc.setdefault("deleted_at", None)
        await self.collection.insert_one(
            doc, **({"session": session} if session is not None else {})
        )
        return chuyen_ban_ghi_mongo(doc)

    # Hàm này dùng để cập nhật tour.
    async def cap_nhat_tour(
        self,
        tour_id: str,
        update_fields,
        expected_version=None,
        session=None,
    ):
        now = datetime.now(timezone.utc)
        update_fields["updated_at"] = now

        query: Dict[str, Any] = tao_dieu_kien_tim_id(tour_id)
        query["deleted_at"] = None
        if expected_version is not None:
            query["version"] = expected_version

        res = await self.collection.find_one_and_update(
            query,
            {"$set": update_fields, "$inc": {"version": 1}},
            return_document=True,
            **({"session": session} if session is not None else {}),
        )
        return chuyen_ban_ghi_mongo(res)

    # Hàm này dùng để mem xóa.
    async def mem_xoa(self, tour_id: str, session=None) -> bool:
        now = datetime.now(timezone.utc)
        query = tao_dieu_kien_tim_id(tour_id)
        query["deleted_at"] = None
        res = await self.collection.update_one(
            query,
            {
                "$set": {
                    "deleted_at": now,
                    "is_active": False,
                    "updated_at": now,
                }
            },
            **({"session": session} if session is not None else {}),
        )
        return res.modified_count > 0

    # Hàm này dùng để cập nhật tour giá bán.
    async def cap_nhat_tour_gia_ban(
        self,
        tour_id: str,
        price_amount: int,
        currency: str = "VND",
        is_purchasable: bool = True,
        preview_enabled: bool = True,
        preview_poi_ids=None,
        session=None,
    ):
        now = datetime.now(timezone.utc)
        update_fields: Dict[str, Any] = {
            "price_amount": price_amount,
            "currency": currency,
            "is_purchasable": is_purchasable,
            "preview_enabled": preview_enabled,
            "updated_at": now,
        }
        if preview_poi_ids is not None:
            update_fields["preview_poi_ids"] = preview_poi_ids

        query = tao_dieu_kien_tim_id(tour_id)
        query["deleted_at"] = None
        res = await self.collection.find_one_and_update(
            query,
            {"$set": update_fields, "$inc": {"pricing_version": 1, "version": 1}},
            return_document=True,
            **({"session": session} if session is not None else {}),
        )
        return chuyen_ban_ghi_mongo(res)


tour_repo = TourRepository()
