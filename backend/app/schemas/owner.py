# Phạm vi sơ đồ đã chốt: CN09 Đăng ký và theo dõi hồ sơ cơ sở; CN10 Tra cứu các địa điểm thuộc sạp; CN11 Gửi và theo dõi đề xuất nội dung; CN12 Xem thông báo; CN13 Xem thống kê của sạp.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
from datetime import datetime
from typing import Dict, Literal, Optional, Any
from pydantic import BaseModel, Field

SubmissionStatus = Literal["pending", "approved", "rejected"]
SubmissionType = Literal["new_poi", "update_poi", "menu_update"]


class OwnerSubmissionCreate(BaseModel):
    poi_id: Optional[str] = None
    submission_type: SubmissionType = "update_poi"
    title: str
    proposed_content: Dict[str, Any]
    owner_notes: Optional[str] = None


class OwnerSubmissionResponse(BaseModel):
    id: str = Field(..., alias="_id")
    owner_id: str
    poi_id: Optional[str] = None
    submission_type: SubmissionType
    title: str
    proposed_content: Dict[str, Any]
    owner_notes: Optional[str] = None
    status: SubmissionStatus = "pending"
    admin_notes: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"populate_by_name": True}


class OwnerReviewAction(BaseModel):
    action: Literal["approve", "reject"]
    admin_notes: Optional[str] = None
