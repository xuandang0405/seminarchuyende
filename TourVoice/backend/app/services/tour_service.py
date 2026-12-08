# Phạm vi sơ đồ đã chốt: CN03 Xem tour và lộ trình; CN16 Quản lý tour.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Dịch vụ xử lý nghiệp vụ Tour du lịch ẩm thực.

T12 / T13 / C15 / SD14 / AD14.
"""

import uuid
from fastapi import HTTPException

from app.db.collections import COLLECTION_POI, COLLECTION_TOURS
from app.repositories.tour_repo import tour_repo
from app.repositories.poi_repo import poi_repo
from app.repositories.reference_repo import (
    dang_rang_buoc_cac_tham_chieu,
    khoa_tham_chieu,
)
from app.schemas.tour import TourPricingUpdateRequest
from app.services.unit_of_work import thuc_hien_trong_giao_dich


# Hàm này dùng để kiểm tra tour các điểm dừng.
async def _kiem_tra_tour_cac_diem_dung(poi_ids, session):
    if not poi_ids:
        raise HTTPException(400, "Tour phải có ít nhất một địa điểm.")
    for poi_id in sorted(set(poi_ids)):
        if not await khoa_tham_chieu(COLLECTION_POI, poi_id, session):
            raise HTTPException(400, f"POI '{poi_id}' không tồn tại hoặc đã bị xóa.")


class TourService:
    # Hàm này dùng để liệt kê công khai các tour.
    async def liet_ke_cong_khai_cac_tour(self, skip: int = 0, limit: int = 50):
        tours = await tour_repo.liet_ke_cong_khai_cac_tour(skip=skip, limit=limit)
        results = []
        for t in tours:
            price = t.get("price_amount", t.get("price_vnd", 0))
            is_paid = t.get("is_paid", price > 0)
            is_purchasable = t.get("is_purchasable", t.get("for_sale", True))
            results.append(
                {
                    "id": str(t["_id"]),
                    "_id": str(t["_id"]),
                    "code": t.get("code") or str(t["_id"]),
                    "title": t.get("name", t.get("title", "")),
                    "name": t.get("name", t.get("title", "")),
                    "description": t.get("description", ""),
                    "localizations": t.get("localizations", {}),
                    "poi_count": len(t.get("poi_ids", [])),
                    "poi_ids": t.get("poi_ids", []),
                    "stops": [
                        {"poi_id": pid, "stop_order": i + 1}
                        for i, pid in enumerate(t.get("poi_ids", []))
                    ],
                    "price_amount": price,
                    "price_vnd": price,
                    "currency": t.get("currency", "VND"),
                    "is_paid": is_paid,
                    "for_sale": is_purchasable,
                    "is_purchasable": is_purchasable,
                    "is_active": t.get("is_active", True),
                    "version": t.get("version", 1),
                }
            )
        return results

    # Hàm này dùng để lấy tour chi tiết.
    async def lay_tour_chi_tiet(self, tour_id: str, lang: str = "vi"):
        tour = await tour_repo.lay_tour_cong_khai(tour_id)
        if not tour:
            return None

        # Tải danh sách địa điểm ẩm thực có thứ tự bằng một truy vấn lô duy nhất
        poi_ids = tour.get("poi_ids", [])
        ordered_pois = []
        if poi_ids:
            cursor = poi_repo.collection.find(
                {
                    "_id": {"$in": poi_ids},
                    "is_active": True,
                    "deleted_at": None,
                }
            )
            poi_docs = await cursor.to_list(length=len(poi_ids))
            ket_qua_1 = {}
            for phan_tu_2 in poi_docs:
                khoa_3 = str(phan_tu_2["_id"])
                gia_tri_4 = phan_tu_2
                ket_qua_1[khoa_3] = gia_tri_4
            poi_map = ket_qua_1
            for pid in poi_ids:
                p = poi_map.get(str(pid))
                if p:
                    ordered_pois.append(
                        {
                            "id": str(p["_id"]),
                            "_id": str(p["_id"]),
                            "name": p.get("name"),
                            "category": p.get("category"),
                            "address": p.get("address"),
                            "location": p.get("location"),
                            "images": p.get("images", []),
                        }
                    )

        price = tour.get("price_amount", tour.get("price_vnd", 0))
        is_paid = tour.get("is_paid", price > 0)
        is_purchasable = tour.get("is_purchasable", tour.get("for_sale", True))
        translated = (tour.get("localizations") or {}).get(lang) or {}
        name = (
            translated.get("name")
            or translated.get("title")
            or tour.get("name", tour.get("title", ""))
        )

        return {
            "id": str(tour["_id"]),
            "_id": str(tour["_id"]),
            "code": tour.get("code") or str(tour["_id"]),
            "title": name,
            "name": name,
            "description": translated.get("description") or tour.get("description", ""),
            "localizations": tour.get("localizations", {}),
            "pois": ordered_pois,
            "stops": [
                {"poi_id": pid, "stop_order": i + 1}
                for i, pid in enumerate(tour.get("poi_ids", []))
            ],
            "price_amount": price,
            "price_vnd": price,
            "currency": tour.get("currency", "VND"),
            "is_paid": is_paid,
            "for_sale": is_purchasable,
            "is_purchasable": is_purchasable,
            "is_active": tour.get("is_active", True),
            "version": tour.get("version", 1),
        }

    # Hàm này dùng để tạo tour.
    async def tao_tour(self, payload, created_by: str):
        poi_ids = payload.get("poi_ids", [])
        tour_id = f"tour_{uuid.uuid4().hex[:12]}"
        code = payload.get("code") or f"TOUR_{uuid.uuid4().hex[:8].upper()}"
        price = payload.get("price_amount", payload.get("price_vnd", 0))
        is_paid = payload.get("is_paid", price > 0)
        is_purchasable = payload.get("is_purchasable", payload.get("for_sale", True))

        doc = {
            "_id": tour_id,
            "code": code,
            "name": payload["name"],
            "description": payload.get("description", ""),
            "localizations": payload.get("localizations", {}),
            "poi_ids": poi_ids,
            "price_amount": price,
            "price_vnd": price,
            "currency": payload.get("currency", "VND"),
            "is_paid": is_paid,
            "is_purchasable": is_purchasable,
            "for_sale": is_purchasable,
            "is_active": payload.get("is_active", True),
            "created_by": created_by,
        }

        # Hàm này dùng để ghi nhận.
        async def ghi_nhan(session):
            await _kiem_tra_tour_cac_diem_dung(poi_ids, session)
            return await tour_repo.tao_tour(dict(doc), session=session)

        created = await thuc_hien_trong_giao_dich(ghi_nhan)
        return {"success": True, "tour": created}

    # Hàm này dùng để cập nhật tour.
    async def cap_nhat_tour(self, tour_id: str, payload, expected_version=None):
        # Hàm này dùng để ghi nhận.
        async def ghi_nhan(session):
            fields = dict(payload)
            if "poi_ids" in fields:
                tour = await tour_repo.lay_theo_id(tour_id, session=session)
                if not tour or tour.get("deleted_at"):
                    return None
                await _kiem_tra_tour_cac_diem_dung(fields["poi_ids"], session)
                stop_ids = set(fields["poi_ids"])
                if tour.get("preview_poi_ids") is not None:
                    ket_qua_5 = []
                    for phan_tu_6 in tour["preview_poi_ids"]:
                        if str(phan_tu_6) in stop_ids:
                            ket_qua_5.append(str(phan_tu_6))
                    fields["preview_poi_ids"] = ket_qua_5
            return await tour_repo.cap_nhat_tour(
                tour_id, fields, expected_version, session=session
            )

        updated = await thuc_hien_trong_giao_dich(ghi_nhan)
        if not updated:
            return {
                "success": False,
                "error": "Xung đột phiên bản tour (Version conflict).",
            }
        if "poi_ids" in payload:
            from app.repositories.route_cache_repo import route_cache_repo

            await route_cache_repo.lam_mat_hieu_luc_tat_ca()
        return {"success": True, "tour": updated}

    # Hàm này dùng để xóa tour.
    async def xoa_tour(self, tour_id: str) -> bool:
        # Hàm này dùng để ghi nhận.
        async def ghi_nhan(session):
            tour = await tour_repo.lay_theo_id(tour_id, session=session)
            if not tour or tour.get("deleted_at"):
                return False
            refs = await dang_rang_buoc_cac_tham_chieu(
                COLLECTION_TOURS, tour_id, session
            )
            if refs:
                raise HTTPException(
                    409, f"Không thể xóa tour vì còn liên kết với {', '.join(refs)}."
                )
            return await tour_repo.mem_xoa(tour_id, session=session)

        return await thuc_hien_trong_giao_dich(ghi_nhan)

    # Hàm này dùng để cập nhật giá bán.
    async def cap_nhat_gia_ban(self, tour_id: str, req):
        # Hàm này dùng để ghi nhận.
        async def ghi_nhan(session):
            tour = await tour_repo.lay_theo_id(tour_id, session=session)
            if not tour or tour.get("deleted_at"):
                return None
            if req.preview_poi_ids is not None:
                if set(req.preview_poi_ids) - {
                    str(pid) for pid in tour.get("poi_ids", [])
                }:
                    raise HTTPException(400, "Điểm nghe thử phải nằm trong tuyến tour.")
                if req.preview_poi_ids:
                    await _kiem_tra_tour_cac_diem_dung(req.preview_poi_ids, session)
            return await tour_repo.cap_nhat_tour_gia_ban(
                tour_id,
                req.price_amount,
                req.currency,
                req.is_purchasable,
                req.preview_enabled,
                req.preview_poi_ids,
                session=session,
            )

        return await thuc_hien_trong_giao_dich(ghi_nhan)


tour_service = TourService()
