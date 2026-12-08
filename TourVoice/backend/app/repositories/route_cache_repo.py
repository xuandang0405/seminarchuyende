"""Repository for route cache collection with TTL and fingerprint lookup."""

from datetime import datetime, timedelta, timezone
from app.repositories.base import BaseRepository
from app.db.collections import COLLECTION_ROUTE_CACHE


class RouteCacheRepository(BaseRepository):
    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(self):
        super().__init__(COLLECTION_ROUTE_CACHE)

    # Hàm này dùng để lấy theo ma nhận diện.
    async def lay_theo_ma_nhan_dien(self, fingerprint: str):
        """Finds cached route if not expired."""
        now = datetime.now(timezone.utc)
        doc = await self.collection.find_one(
            {"fingerprint": fingerprint, "expires_at": {"$gt": now}}
        )
        return doc

    # Hàm này dùng để lưu đường đi.
    async def luu_duong_di(
        self, fingerprint: str, mode: str, route_data, ttl_hours: int = 24
    ) -> None:
        """Upserts a calculated route into cache with expiration date."""
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=ttl_hours)

        cache_doc = {
            "fingerprint": fingerprint,
            "mode": mode,
            "route": route_data,
            "created_at": now,
            "expires_at": expires_at,
        }
        await self.collection.update_one(
            {"fingerprint": fingerprint}, {"$set": cache_doc}, upsert=True
        )

    # Hàm này dùng để lam mất hiệu lực tất cả.
    async def lam_mat_hieu_luc_tat_ca(self) -> int:
        """Invalidates all cached routes (called when POI coordinates or tours are updated)."""
        res = await self.collection.delete_many({})
        return res.deleted_count


route_cache_repo = RouteCacheRepository()
