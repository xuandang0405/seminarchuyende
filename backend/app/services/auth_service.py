# Phạm vi sơ đồ đã chốt: CN24 Quản lý tài khoản và bảo mật.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Dịch vụ Xác thực & Kiểm soát truy cập (Authentication & Access Control).

U01 / U02 / U03 / O01 / SD02 / AD02 / SD08 / AD08.
Triển khai JWT access tokens + quản lý phiên làm mới (refresh sessions) lưu trữ phía máy chủ trong auth_sessions.
"""

from datetime import datetime, timezone, timedelta
import uuid
import jwt

from app.core.config import settings
from app.core.security import kiem_tra_mat_khau, bam_mat_khau
from app.core.permissions import ROLES_DEFINITION
from app.repositories.auth_repo import auth_repo
from app.repositories.owner_repo import owner_repo


class AuthService:
    # Hàm này dùng để tạo token đăng nhập có chữ ký và thời hạn.
    def tao_truy_cap_token(
        self, user_id: str, role: str, auth_version: int, session_id: str
    ) -> str:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )
        payload = {
            "sub": user_id,
            "sid": session_id,
            "role": role,
            "auth_version": auth_version,
            "exp": expire,
            "iat": datetime.now(timezone.utc),
        }
        return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

    # Hàm này dùng để đăng nhập.
    async def dang_nhap(
        self,
        email: str,
        password: str,
        ip_address=None,
        user_agent=None,
    ):
        user = await auth_repo.lay_tai_khoan_theo_email(email)
        if not user:
            return {"success": False, "error": "Email hoặc mật khẩu không chính xác."}

        if not user.get("is_active", True):
            return {"success": False, "error": "Tài khoản đã bị khóa hoặc tạm ngưng."}

        # Kiểm tra tài khoản chỉ đăng nhập bằng Google (không có mật khẩu cục bộ)
        if not user.get("password_hash"):
            return {
                "success": False,
                "error": "Tài khoản này được đăng ký qua Google. Vui lòng đăng nhập bằng nút Google.",
            }

        if not kiem_tra_mat_khau(password, user["password_hash"]):
            return {"success": False, "error": "Email hoặc mật khẩu không chính xác."}

        role_name = user.get("role", "user")
        role_doc = await auth_repo.lay_vai_tro_theo_ten(role_name)
        if role_doc:
            permissions = role_doc.get("permissions", [])
        else:
            permissions = []

        # Tạo phiên làm mới (refresh session)
        session_id = f"sess_{uuid.uuid4().hex}"
        refresh_token = f"ref_{uuid.uuid4().hex}_{uuid.uuid4().hex}"
        token_family_id = f"fam_{uuid.uuid4().hex[:12]}"
        auth_version = user.get("auth_version", 1)
        refresh_expire = datetime.now(timezone.utc) + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        )

        await auth_repo.tao_phien(
            session_id=session_id,
            user_id=user["_id"],
            refresh_token=refresh_token,
            token_family_id=token_family_id,
            auth_version=auth_version,
            expires_at=refresh_expire,
            ip_address=ip_address,
            user_agent=user_agent,
            authenticated_at=datetime.now(timezone.utc),
        )

        access_token = self.tao_truy_cap_token(
            user["_id"], role_name, auth_version, session_id
        )

        return {
            "success": True,
            "access_token": access_token,
            "token_type": "bearer",
            "session_id": session_id,
            "refresh_token": refresh_token,
            "user": {
                "id": user["_id"],
                "email": user["email"],
                "full_name": user.get("full_name"),
                "role": role_name,
                "is_verified": user.get("is_verified", False),
                "is_poi_owner_verified": user.get("is_poi_owner_verified", False),
                "avatar_url": user.get("avatar_url"),
                "permissions": permissions,
            },
        }

    # Hàm này dùng để làm mới phiên.
    async def lam_moi_phien(
        self,
        session_id: str,
        incoming_refresh_token: str,
        ip_address=None,
        user_agent=None,
    ):
        """Thu hồi mã làm mới cũ, tạo mã mới (rotate refresh token) và trả về cặp token mới."""
        new_refresh_token = f"ref_{uuid.uuid4().hex}_{uuid.uuid4().hex}"
        new_expire = datetime.now(timezone.utc) + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        )

        updated_session = await auth_repo.xac_minh_va_doi_vong_phien(
            session_id=session_id,
            incoming_refresh_token=incoming_refresh_token,
            new_refresh_token=new_refresh_token,
            new_expires_at=new_expire,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        if not updated_session:
            return {
                "success": False,
                "error": "Phiên làm việc không hợp lệ hoặc đã hết hạn.",
            }

        user = await auth_repo.lay_tai_khoan_theo_id(updated_session["user_id"])
        if not user or not user.get("is_active", True):
            return {
                "success": False,
                "error": "Tài khoản không tồn tại hoặc đã bị khóa.",
            }

        # Kiểm tra phiên bản xác thực auth_version (nếu đổi mật khẩu thì phiên cũ bị vô hiệu)
        if user.get("auth_version", 1) != updated_session.get("auth_version", 1):
            return {"success": False, "error": "Phiên đăng nhập đã bị vô hiệu hóa."}

        role_name = user.get("role", "user")
        access_token = self.tao_truy_cap_token(
            user["_id"], role_name, user.get("auth_version", 1), session_id
        )

        return {
            "success": True,
            "access_token": access_token,
            "refresh_token": new_refresh_token,
            "session_id": session_id,
        }

    # Hàm này dùng để đăng xuất tất cả.
    async def dang_xuat_tat_ca(self, user_id: str) -> bool:
        """Hủy tất cả các phiên đăng nhập đang hoạt động của người dùng và tăng auth_version."""
        await auth_repo.thu_hoi_tat_ca_tai_khoan_cac_phien(user_id)
        await auth_repo.tang_xac_thuc_phien_ban(user_id)
        return True

    # Hàm này dùng để thu hồi tài khoản phiên.
    async def thu_hoi_tai_khoan_phien(self, user_id: str, session_id: str) -> bool:
        """Hủy một phiên đăng nhập cụ thể thuộc sở hữu của người dùng."""
        return await auth_repo.thu_hoi_tai_khoan_phien(user_id, session_id)

    # Hàm này dùng để xác thực lai.
    async def xac_thuc_lai(self, user_id: str, password: str):
        """Tái xác thực người dùng cho các tác vụ nhạy cảm."""
        user = await auth_repo.lay_tai_khoan_theo_id(user_id)
        if not user:
            return {"success": False, "error": "Người dùng không tồn tại."}

        if not user.get("password_hash"):
            return {
                "success": False,
                "error": "Tài khoản chưa thiết lập mật khẩu (đăng nhập bằng Google).",
            }

        if not kiem_tra_mat_khau(password, user["password_hash"]):
            return {"success": False, "error": "Mật khẩu xác nhận không chính xác."}

        return {"success": True, "message": "Xác thực thành công."}

    # Hàm này dùng để đăng ký chủ sạp.
    async def dang_ky_chu_sap(
        self, email: str, password: str, full_name: str, business_name: str
    ):
        """Đăng ký tài khoản chủ cơ sở (POI Owner) ở trạng thái chờ xét duyệt (pending)."""
        normalized_email = email.strip().lower()
        existing = await auth_repo.lay_tai_khoan_theo_email(normalized_email)
        if existing:
            return {
                "success": False,
                "error": "Email này đã được đăng ký trong hệ thống.",
            }

        user_id = f"user_{uuid.uuid4().hex[:12]}"
        pwd_hash = bam_mat_khau(password)

        user_doc = {
            "_id": user_id,
            "email": normalized_email,
            "full_name": full_name,
            "password_hash": pwd_hash,
            "role": "poi_owner",
            "is_active": True,
            "is_verified": True,
            "is_poi_owner_verified": False,  # Chờ Admin xét duyệt
            "auth_version": 1,
            "pii_encrypted": None,
        }
        await auth_repo.tao_tai_khoan(user_doc)

        # Tạo bản ghi đăng ký chờ duyệt
        reg = await owner_repo.tao_ho_so_dang_ky(
            user_id=user_id, business_name=business_name
        )

        return {
            "success": True,
            "user_id": user_id,
            "registration_id": reg["_id"],
            "status": "pending",
            "message": "Đăng ký thành công! Hồ sơ của bạn đang chờ Admin xét duyệt.",
        }

    # Hàm này dùng để đăng ký đủ khách.
    async def dang_ky_du_khach(
        self,
        email: str,
        password: str,
        full_name: str,
        confirm_password=None,
        guest_credential=None,
        ip_address=None,
        user_agent=None,
    ):
        """Đăng ký tài khoản du khách với vai trò mặc định 'user' (Section 4 & BR-ACCESS-04)."""
        clean_email = email.strip().lower()
        if confirm_password and password != confirm_password:
            return {"success": False, "error": "Mật khẩu xác nhận không khớp."}

        if len(password) < 6:
            return {"success": False, "error": "Mật khẩu phải có ít nhất 6 ký tự."}

        existing = await auth_repo.lay_tai_khoan_theo_email(clean_email)
        if existing:
            return {
                "success": False,
                "error": "Email này đã được đăng ký trong hệ thống.",
            }

        user_id = f"user_{uuid.uuid4().hex[:10]}"
        pwd_hash = bam_mat_khau(password)

        user_doc = {
            "_id": user_id,
            "email": clean_email,
            "password_hash": pwd_hash,
            "full_name": full_name.strip(),
            "role": "user",  # Mặc định nghiêm ngặt vai trò 'user'
            "is_active": True,
            "is_verified": True,
            "is_poi_owner_verified": False,
            "auth_version": 1,
            "pii_encrypted": None,
        }
        await auth_repo.tao_tai_khoan(user_doc)

        # Chuyển nhượng hạn mức phiên khách vãng lai nếu có guest_credential
        merged_quota = False
        if guest_credential:
            from app.services.guest_service import guest_service

            claim_res = await guest_service.nhan_khach_phien(user_id, guest_credential)
            merged_quota = claim_res.get("claimed", False)

        # Tạo phiên đăng nhập và mã truy cập JWT
        login_res = await self.dang_nhap(
            email=clean_email,
            password=password,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        if login_res.get("success"):
            login_res["merged_guest_quota"] = merged_quota
            login_res["message"] = "Đăng ký tài khoản du khách thành công."
            return login_res

        return {
            "success": True,
            "user_id": user_id,
            "email": clean_email,
            "role": "user",
            "message": "Đăng ký tài khoản thành công.",
        }

    # Hàm này dùng để đổi mật khẩu.
    async def doi_mat_khau(self, user_id: str, old_password: str, new_password: str):
        user = await auth_repo.lay_tai_khoan_theo_id(user_id)
        if not user:
            return {"success": False, "error": "Người dùng không tồn tại."}

        if not user.get("password_hash"):
            return {
                "success": False,
                "error": "Tài khoản này đăng nhập qua Google và chưa thiết lập mật khẩu.",
            }

        if not kiem_tra_mat_khau(old_password, user["password_hash"]):
            return {"success": False, "error": "Mật khẩu hiện tại không chính xác."}

        if len(new_password) < 6:
            return {"success": False, "error": "Mật khẩu mới phải có ít nhất 6 ký tự."}

        new_hash = bam_mat_khau(new_password)
        await auth_repo.cap_nhat_tai_khoan(user_id, {"password_hash": new_hash})
        await auth_repo.tang_xac_thuc_phien_ban(user_id)
        await auth_repo.thu_hoi_tat_ca_tai_khoan_cac_phien(user_id)

        return {
            "success": True,
            "message": "Đổi mật khẩu thành công. Vui lòng đăng nhập lại.",
        }


auth_service = AuthService()
