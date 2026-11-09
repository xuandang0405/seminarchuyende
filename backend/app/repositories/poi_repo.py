# Phạm vi sơ đồ đã chốt: CN01 Khám phá địa điểm trên bản đồ; CN10 Tra cứu các địa điểm thuộc sạp; CN14 Quản lý địa điểm.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Kho lưu trữ (Repository) cho bộ sưu tập POI (Địa điểm ẩm thực).

BẤT BIẾN QUAN TRỌNG:
- Sử dụng COLLECTION_POI ("POI").
- Các truy vấn công khai BẮT BUỘC lọc { "is_active": True, "deleted_at": None }.
- Sử dụng chỉ mục không gian 2dsphere cho find_nearby.
- Khóa lạc quan (optimistic locking) qua trường 'version'.
"""

from typing import Any, Dict
from datetime import datetime, timezone
import re
from app.repositories.base import (
    BaseRepository,
    tao_dieu_kien_tim_id,
    chuyen_ban_ghi_mongo,
)
from app.db.collections import (
    COLLECTION_POI,
    COLLECTION_POI_LOCALIZATIONS,
    COLLECTION_MENU_ITEM,
)


VIETNAMESE_CHAR_MAP = {
    "a": "[aàáảãạăằắẳẵặâầấẩẫậ]",
    "e": "[eèéẻẽẹêềếểễệ]",
    "i": "[iìíỉĩị]",
    "o": "[oòóỏõọôồốổỗộơờớởỡợ]",
    "u": "[uùúủũụưừứửữự]",
    "y": "[yỳýỷỹỵ]",
    "d": "[dđ]",
}


# Hàm này dùng để sang tieng viet b iểu thức tìm kiếm.
def sang_tieng_viet_bieu_thuc_tim_kiem(text: str) -> str:
    result = []
    for ch in text:
        lower = ch.lower()
        if lower in VIETNAMESE_CHAR_MAP:
            result.append(VIETNAMESE_CHAR_MAP[lower])
        else:
            result.append(re.escape(ch))
    return "".join(result)


class POIRepository(BaseRepository):
    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(self):
        super().__init__(COLLECTION_POI)

    # Hàm này dùng để các bản dịch bảng dữ liệu.
    @property
    def cac_ban_dich_bang_du_lieu(self):
        return self.db[COLLECTION_POI_LOCALIZATIONS]

    # Hàm này dùng để noi đúng truy vấn.
    def noi_dung_truy_van(self, poi_id, version):
        query = {
            **tao_dieu_kien_tim_id(poi_id),
            "deleted_at": None,
            "content_version": version,
        }
        if version == 1:
            query.pop("content_version")
            query["$or"] = [
                {"content_version": 1},
                {"content_version": {"$exists": False}},
            ]
        return query

    # Hàm này dùng để khóa phiên bản noi đúng.
    async def khoa_phien_ban_noi_dung(self, poi_id, version, session=None):
        result = await self.collection.update_one(
            self.noi_dung_truy_van(poi_id, version),
            {"$inc": {"localization_revision": 1}},
            **({"session": session} if session else {}),
        )
        return bool(result.matched_count)

    # Hàm này dùng để lấy địa điểm công khai theo id.
    async def lay_dia_diem_cong_khai_theo_id(self, poi_id: str):
        """Lấy thông tin POI nếu đang kích hoạt và chưa bị xóa mềm."""
        q = tao_dieu_kien_tim_id(poi_id)
        q["is_active"] = True
        q["deleted_at"] = None
        doc = await self.collection.find_one(q)
        return chuyen_ban_ghi_mongo(doc)

    # Hàm này dùng để tìm công khai.
    async def tim_cong_khai(
        self,
        skip: int = 0,
        limit: int = 50,
        category=None,
        search=None,
        include_inactive: bool = False,
    ):
        query: Dict[str, Any] = {
            "deleted_at": None,
        }
        if not include_inactive:
            query["is_active"] = True
        if category:
            query["category"] = category
        if search and search.strip():
            safe_search = re.escape(search.strip()[:100])
            query["$or"] = [
                {"name": {"$regex": safe_search, "$options": "i"}},
                {"description": {"$regex": safe_search, "$options": "i"}},
                {"address": {"$regex": safe_search, "$options": "i"}},
            ]
        cursor = (
            self.collection.find(query)
            .sort([("audio_priority", -1), ("_id", 1)])
            .skip(skip)
            .limit(limit)
        )
        return await cursor.to_list(length=limit)

    # Hàm này dùng để tìm gan day dia ly gan.
    async def tim_gan_day_dia_ly_gan(
        self,
        longitude: float,
        latitude: float,
        max_distance_meters: float = 2000.0,
        category=None,
        limit: int = 20,
    ):
        """Truy vấn tìm địa điểm lân cận bằng MongoDB aggregation $geoNear.

        Tính toán trực tiếp và trả về `straight_line_distance_m` theo đơn vị mét (SI).
        """
        from app.services.geo_service import haversine_khoang_cach_met

        match_criteria: Dict[str, Any] = {
            "is_active": True,
            "deleted_at": None,
        }
        if category:
            match_criteria["category"] = category

        pipeline = [
            {
                "$geoNear": {
                    "near": {
                        "type": "Point",
                        "coordinates": [float(longitude), float(latitude)],
                    },
                    "distanceField": "straight_line_distance_m",
                    "maxDistance": float(max_distance_meters),
                    "query": match_criteria,
                    "spherical": True,
                }
            },
            {"$limit": limit},
        ]

        try:
            results = await self.tong_hop_sang_liet_ke(
                self.collection, pipeline, length=limit
            )
            return results
        except Exception:
            # Dự phòng truy vấn thường + công thức Haversine Python nếu chỉ mục geoNear chưa sẵn sàng
            fallback_query = {
                "is_active": True,
                "deleted_at": None,
            }
            if category:
                fallback_query["category"] = category
            cursor = self.collection.find(fallback_query).limit(100)
            items = await cursor.to_list(length=100)
            with_dist = []
            for item in items:
                loc = item.get("location", {}).get("coordinates")
                if loc and len(loc) >= 2:
                    dist = haversine_khoang_cach_met(
                        latitude, longitude, loc[1], loc[0]
                    )
                    if dist <= max_distance_meters:
                        item["straight_line_distance_m"] = round(dist, 1)
                        with_dist.append(item)

            # Hàm này cung cấp giá trị cho thao tác ngay bên dưới.
            def lay_khoang_cach_dia_diem(x):
                return x["straight_line_distance_m"]

            with_dist.sort(key=lay_khoang_cach_dia_diem)
            return with_dist[:limit]

    # Hàm này dùng để tìm gan day.
    async def tim_gan_day(
        self,
        longitude: float,
        latitude: float,
        max_distance_meters: float = 1000.0,
        category=None,
        limit: int = 50,
    ):
        """Hàm bao bọc tương thích ngược gọi find_nearby_geo_near."""
        return await self.tim_gan_day_dia_ly_gan(
            longitude=longitude,
            latitude=latitude,
            max_distance_meters=max_distance_meters,
            category=category,
            limit=limit,
        )

    # Hàm này dùng để tìm kiếm các địa điểm.
    async def tim_kiem_cac_dia_diem(
        self, query: str, category=None, skip: int = 0, limit: int = 20
    ):
        """Tìm kiếm POI trên tên, mô tả, địa chỉ, món ăn và nội dung đa ngôn ngữ."""
        raw_query = query.strip()[:100]
        if not raw_query:
            return []
        viet_pattern = sang_tieng_viet_bieu_thuc_tim_kiem(raw_query)

        # 1. Khớp theo nội dung bản địa hóa (đa ngôn ngữ)
        loc_cursor = self.cac_ban_dich_bang_du_lieu.find(
            {
                "$or": [
                    {"name": {"$regex": viet_pattern, "$options": "i"}},
                    {"description": {"$regex": viet_pattern, "$options": "i"}},
                ]
            },
            {"poi_id": 1},
        ).limit(50)
        ket_qua_1 = []
        for phan_tu_2 in await loc_cursor.to_list(length=50):
            if "poi_id" in phan_tu_2:
                ket_qua_1.append(phan_tu_2["poi_id"])
        matched_loc_ids = ket_qua_1

        # 2. Khớp theo món ăn trong bộ sưu tập menu_items
        menu_cursor = (
            self.db[COLLECTION_MENU_ITEM]
            .find(
                {
                    "$or": [
                        {"name": {"$regex": viet_pattern, "$options": "i"}},
                        {"description": {"$regex": viet_pattern, "$options": "i"}},
                    ],
                    "is_available": True,
                },
                {"poi_id": 1},
            )
            .limit(50)
        )
        ket_qua_3 = []
        for phan_tu_4 in await menu_cursor.to_list(length=50):
            if "poi_id" in phan_tu_4:
                ket_qua_3.append(phan_tu_4["poi_id"])
        matched_menu_poi_ids = ket_qua_3

        all_matched_ids = list(set(matched_loc_ids + matched_menu_poi_ids))

        poi_query: Dict[str, Any] = {
            "is_active": True,
            "deleted_at": None,
            "location.coordinates": {"$exists": True, "$type": "array"},
            "$or": [
                {"name": {"$regex": viet_pattern, "$options": "i"}},
                {"description": {"$regex": viet_pattern, "$options": "i"}},
                {"address": {"$regex": viet_pattern, "$options": "i"}},
                {"code": {"$regex": re.escape(raw_query), "$options": "i"}},
            ],
        }
        if all_matched_ids:
            poi_query["$or"].append({"_id": {"$in": all_matched_ids}})

        if category and category != "all":
            poi_query["category"] = category

        cursor = (
            self.collection.find(poi_query)
            .skip(skip)
            .limit(limit)
            .sort("audio_priority", -1)
        )
        results = await cursor.to_list(length=limit)

        # Loại bỏ các tọa độ bị thiếu, null hoặc giả định (0, 0)
        valid_results = []
        for doc in results:
            coords = doc.get("location", {}).get("coordinates")
            if (
                coords
                and len(coords) >= 2
                and isinstance(coords[0], (int, float))
                and isinstance(coords[1], (int, float))
            ):
                if abs(coords[0]) > 0.0001 and abs(coords[1]) > 0.0001:
                    valid_results.append(doc)
        return valid_results

    # Hàm này dùng để tìm trong giới hạn bản đồ.
    async def tim_trong_gioi_han_ban_do(
        self,
        min_lon: float,
        min_lat: float,
        max_lon: float,
        max_lat: float,
        category=None,
        limit: int = 50,
    ):
        """Tìm các POI nằm trong khung nhìn chữ nhật [min_lon, min_lat, max_lon, max_lat]."""
        query: Dict[str, Any] = {
            "is_active": True,
            "deleted_at": None,
            "location": {
                "$geoWithin": {"$box": [[min_lon, min_lat], [max_lon, max_lat]]}
            },
        }
        if category and category != "all":
            query["category"] = category

        try:
            cursor = self.collection.find(query).limit(limit).sort("audio_priority", -1)
            return await cursor.to_list(length=limit)
        except Exception:
            # Dự phòng cho môi trường kiểm thử không hỗ trợ toán tử $geoWithin
            fallback_query: Dict[str, Any] = {
                "is_active": True,
                "deleted_at": None,
            }
            if category and category != "all":
                fallback_query["category"] = category
            cursor = self.collection.find(fallback_query).limit(100)
            items = await cursor.to_list(length=100)
            matched = []
            for item in items:
                coords = item.get("location", {}).get("coordinates", [])
                if len(coords) >= 2:
                    lon, lat = coords[0], coords[1]
                    if min_lon <= lon <= max_lon and min_lat <= lat <= max_lat:
                        matched.append(item)

            # Hàm này cung cấp giá trị cho thao tác ngay bên dưới.
            def lay_uu_tien_am_thanh(x):
                return x.get("audio_priority", 0)

            matched.sort(key=lay_uu_tien_am_thanh, reverse=True)
            return matched[:limit]

    # Hàm này dùng để tìm theo chủ sạp.
    async def tim_theo_chu_sap(self, owner_id: str, skip: int = 0, limit: int = 50):
        """Truy vấn địa điểm trong phạm vi sở hữu của chủ cơ sở."""
        query = {
            "owner_id": owner_id,
            "deleted_at": None,
        }
        cursor = (
            self.collection.find(query).skip(skip).limit(limit).sort("created_at", -1)
        )
        return await cursor.to_list(length=limit)

    # Hàm này dùng để đếm công khai.
    async def dem_cong_khai(self, category=None, include_inactive: bool = False) -> int:
        query: Dict[str, Any] = {"deleted_at": None}
        if not include_inactive:
            query["is_active"] = True
        if category:
            query["category"] = category
        return await self.collection.count_documents(query)

    # Hàm này dùng để tạo địa điểm.
    async def tao_dia_diem(self, doc, session=None):
        now = datetime.now(timezone.utc)
        doc.setdefault("version", 1)
        doc.setdefault("content_version", 1)
        doc.setdefault("is_active", True)
        doc.setdefault("activation_requested", False)
        doc.setdefault("deleted_at", None)
        doc.setdefault("created_at", now)
        doc.setdefault("updated_at", now)
        await self.collection.insert_one(
            doc, **({"session": session} if session else {})
        )
        return doc

    # Hàm này dùng để cập nhật địa điểm kem phiên bản.
    async def cap_nhat_dia_diem_kem_phien_ban(
        self,
        poi_id: str,
        update_fields,
        expected_version: int,
        content_changed: bool = False,
        session=None,
    ):
        """Cập nhật dữ liệu với cơ chế khóa lạc quan (optimistic concurrency)."""
        now = datetime.now(timezone.utc)
        update_fields["updated_at"] = now

        inc_fields = {"version": 1}
        if content_changed:
            inc_fields["content_version"] = 1

        query = tao_dieu_kien_tim_id(poi_id)
        query["version"] = expected_version
        query["deleted_at"] = None

        result = await self.collection.find_one_and_update(
            query,
            {"$set": update_fields, "$inc": inc_fields},
            return_document=True,
            **({"session": session} if session else {}),
        )
        return chuyen_ban_ghi_mongo(result)

    # Hàm này dùng để mem xóa.
    async def mem_xoa(self, poi_id: str, session=None) -> bool:
        now = datetime.now(timezone.utc)
        query = tao_dieu_kien_tim_id(poi_id)
        query["deleted_at"] = None
        result = await self.collection.update_one(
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
        return result.modified_count > 0

    # Hàm này dùng để lấy các bản dịch.
    async def lay_cac_ban_dich(self, poi_id: str):
        cursor = self.cac_ban_dich_bang_du_lieu.find({"poi_id": poi_id})
        return await cursor.to_list(length=50)

    # Hàm này dùng để lấy bản dịch theo ngôn ngữ.
    async def lay_ban_dich_theo_ngon_ngu(self, poi_id: str, lang: str):
        return await self.cac_ban_dich_bang_du_lieu.find_one(
            {"poi_id": poi_id, "lang": lang}
        )

    # Hàm này dùng để them hoặc cập nhật bản dịch.
    async def them_hoac_cap_nhat_ban_dich(self, loc_doc, session=None):
        now = datetime.now(timezone.utc)
        loc_doc["updated_at"] = now
        await self.cac_ban_dich_bang_du_lieu.update_one(
            {"poi_id": loc_doc["poi_id"], "lang": loc_doc["lang"]},
            {"$set": loc_doc},
            upsert=True,
            **({"session": session} if session else {}),
        )
        return loc_doc


poi_repo = POIRepository()
