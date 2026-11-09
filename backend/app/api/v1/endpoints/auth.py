# Phạm vi sơ đồ đã chốt: CN09 Đăng ký và theo dõi hồ sơ cơ sở; CN24 Quản lý tài khoản và bảo mật.
# Xem docs/BAN_DO_24_CHUC_NANG_BACKEND.md để đi từ sơ đồ tới mã đang chạy.
"""Router cho các endpoint Xác thực Người Dùng & An Toàn Bảo Mật.

Bao gồm các chức năng cốt lõi:
- Đăng nhập bằng Email/Mật khẩu kèm giới hạn tần suất (rate-limit) và mã hóa bcrypt.
- Đăng nhập và liên kết tài khoản qua Google OAuth 2.0 / OpenID Connect.
- Xoay vòng vé Refresh Token thông qua HttpOnly Cookie.
- Khởi tạo và kiểm thực token CSRF chống tấn công Cross-Site Request Forgery.
- Khôi phục mật khẩu (quên mật khẩu, đặt lại mật khẩu, đổi mật khẩu).
- Quản lý phiên đăng nhập đang hoạt động (danh sách phiên, thu hồi phiên, đăng xuất toàn bộ).
"""

from typing import Any, Dict, Optional
from pydantic import BaseModel, EmailStr, Field
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status, Query
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordBearer
import jwt
import urllib.parse
import hashlib

from app.core.config import settings
from app.services.rate_limit_service import kiem_tra_gioi_han_tan_suat
from app.core.security import (
    tao_csrf_token,
    xac_minh_csrf_token,
)
from app.services.auth_service import auth_service
from app.services.google_auth_service import google_auth_service
from app.services.password_recovery_service import password_recovery_service
from app.repositories.auth_repo import auth_repo

router = APIRouter(prefix="/auth", tags=["Authentication & Security"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


# =============================================================================
# SCHEMAS
# =============================================================================


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    session_id: Optional[str] = None
    refresh_token: Optional[str] = None


class RegisterOwnerRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6)
    full_name: str
    business_name: str


class RegisterTouristRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6)
    confirm_password: Optional[str] = None
    full_name: str
    guest_credential: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=6)


class ReauthenticateRequest(BaseModel):
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(..., min_length=6)


class GoogleStartRequest(BaseModel):
    return_to: Optional[str] = "/"


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


# Hàm này dùng để lấy dau hieu trình duyệt.
def lay_dau_hieu_trinh_duyet(request: Request) -> str:
    """Computes a browser binding fingerprint based on User-Agent."""
    ua = request.headers.get("User-Agent", "unknown")
    return hashlib.sha256(ua.encode("utf-8")).hexdigest()[:32]


# Hàm này dùng để đặt cookie phiên đăng nhập.
def dat_cookie_phien_dang_nhap(
    response: Response,
    session_id: str,
    refresh_token: str,
    access_token: Optional[str] = None,
):
    """Sets secure HttpOnly cookie for refresh token rotation."""
    if access_token:
        response.set_cookie(
            "tourvoice_access_token",
            access_token,
            httponly=True,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            path="/",
        )
    cookie_value = f"{session_id}:{refresh_token}"
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=cookie_value,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/",
    )


# Hàm này dùng để xóa cookie phiên đăng nhập.
def xoa_cookie_phien_dang_nhap(response: Response):
    """Clears both access and refresh cookies."""
    response.delete_cookie("tourvoice_access_token", path="/")
    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        path="/",
    )


# =============================================================================
# DEPENDENCIES
# =============================================================================


# Hàm này dùng để lấy tài khoản hiện tại.
async def lay_tai_khoan_hien_tai(
    token: Optional[str] = Depends(oauth2_scheme), request: Request = None
) -> Dict[str, Any]:
    """Resolves authenticated user from Bearer access token."""
    if not token and request:
        token = request.cookies.get("tourvoice_access_token")
    if not token:
        # Check Authorization header directly if oauth2_scheme returned None
        if request:
            auth_header = request.headers.get("Authorization")
        else:
            auth_header = None
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yêu cầu xác thực (thiếu Bearer token).",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token không hợp lệ hoặc đã hết hạn.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token payload không hợp lệ.",
        )

    user = await auth_repo.lay_tai_khoan_theo_id(user_id)
    if not user or not user.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại hoặc đã bị khóa.",
        )

    # Check auth_version
    token_auth_version = payload.get("auth_version", 1)
    if user.get("auth_version", 1) != token_auth_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã bị vô hiệu hóa.",
        )
    session_id = payload.get("sid")
    if session_id and not await auth_repo.la_phien_dang_hoat_dong(
        session_id, user_id, token_auth_version
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hiệu lực.",
        )
    user["session_id"] = session_id

    # Attach permissions
    role_name = user.get("role", "user")
    role_doc = await auth_repo.lay_vai_tro_theo_ten(role_name)
    if role_doc:
        user["permissions"] = role_doc.get("permissions", [])
    else:
        user["permissions"] = []

    return user


# Hàm này dùng để lấy tài khoản neu đã đăng nhập.
async def lay_tai_khoan_neu_da_dang_nhap(
    token: Optional[str] = Depends(oauth2_scheme), request: Request = None
) -> Optional[Dict[str, Any]]:
    """Resolves authenticated user from Bearer access token if present, returns None if not authenticated."""
    if not token and request:
        token = request.cookies.get("tourvoice_access_token")
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]

    if not token or token in ("undefined", "null", ""):
        return None

    try:
        return await lay_tai_khoan_hien_tai(token=token, request=request)
    except HTTPException as error:
        if error.status_code != 401:
            raise
        return None


# Hàm này dùng để yêu cầu quyen admin.
async def yeu_cau_quyen_admin(
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
) -> Dict[str, Any]:
    if current_user.get("role") not in ("super_admin", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Yêu cầu quyền Quản trị viên (Admin).",
        )
    return current_user


# Hàm này dùng để yêu cầu admin hoặc chủ sạp đã duyet.
async def yeu_cau_admin_hoac_chu_sap_da_duyet(
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
) -> Dict[str, Any]:
    if current_user.get("role") not in ("admin", "super_admin") and not (
        current_user.get("role") == "poi_owner"
        and current_user.get("is_poi_owner_verified")
    ):
        raise HTTPException(403, "Yêu cầu tài khoản chủ quán đã được xác minh.")
    return current_user


# Hàm này dùng để yêu cầu quyen super admin.
async def yeu_cau_quyen_super_admin(
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
) -> Dict[str, Any]:
    if current_user.get("role") != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Yêu cầu quyền Quản trị tối cao (Super Admin).",
        )
    return current_user


# Hàm này dùng để yêu cầu quyen chủ sạp.
async def yeu_cau_quyen_chu_sap(
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
) -> Dict[str, Any]:
    if current_user.get("role") not in ("poi_owner", "admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Yêu cầu tài khoản Chủ quán (POI Owner).",
        )
    return current_user


# =============================================================================
# CSRF & BOOTSTRAP ENDPOINT
# =============================================================================


# Hàm này dùng để lấy csrf.
@router.get("/csrf", name="get_csrf")
async def lay_csrf(response: Response):
    """Bootstraps CSRF token for web application and sets non-HttpOnly cookie."""
    token = tao_csrf_token()
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=token,
        httponly=False,  # Readable by frontend JS to attach X-CSRF-Token header
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )
    return {"csrf_token": token}


# =============================================================================
# AUTHENTICATION ENDPOINTS
# =============================================================================


# Hàm này dùng để đăng nhập.
@router.post("/login", name="login")
async def dang_nhap(req: LoginRequest, request: Request, response: Response):
    """Logs in with email/password and sets HttpOnly refresh cookie."""
    if request.client:
        client_ip = request.client.host
    else:
        client_ip = None
    ua = request.headers.get("User-Agent")

    await kiem_tra_gioi_han_tan_suat(
        "login:" + str(client_ip) + ":" + req.email.lower(), 10, 300
    )
    res = await auth_service.dang_nhap(
        email=req.email,
        password=req.password,
        ip_address=client_ip,
        user_agent=ua,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=res.get("error")
        )

    guest_credential = request.cookies.get("guest_session_credential")
    if guest_credential and res.get("user", {}).get("role") == "user":
        from app.services.guest_service import guest_service

        await guest_service.nhan_khach_phien(res["user"]["id"], guest_credential)
        response.delete_cookie("guest_session_credential", path="/")
    dat_cookie_phien_dang_nhap(
        response, res["session_id"], res["refresh_token"], res.get("access_token")
    )
    return res


# Hàm này dùng để quan tri đăng nhập.
@router.post("/admin/login", name="admin_login")
async def quan_tri_dang_nhap(req: LoginRequest, request: Request, response: Response):
    """Logs in specifically for Administrators and POI Owners with issued credentials."""
    if request.client:
        client_ip = request.client.host
    else:
        client_ip = None
    ua = request.headers.get("User-Agent")

    await kiem_tra_gioi_han_tan_suat(
        "login:" + str(client_ip) + ":" + req.email.lower(), 10, 300
    )
    res = await auth_service.dang_nhap(
        email=req.email,
        password=req.password,
        ip_address=client_ip,
        user_agent=ua,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=res.get("error")
        )

    user_role = res.get("user", {}).get("role")
    if user_role not in ("admin", "super_admin", "poi_owner"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản này là tài khoản Người dùng / Du khách, không có quyền truy cập Cổng Quản Trị. Vui lòng đăng nhập qua Cổng Du Khách bằng Google.",
        )

    dat_cookie_phien_dang_nhap(
        response, res["session_id"], res["refresh_token"], res.get("access_token")
    )
    return res


# Hàm này dùng để làm mới token.
@router.post("/refresh", name="refresh_token")
async def lam_moi_token(
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = None,
):
    """Refreshes access token with rotation. Reads from HttpOnly cookie or request body."""
    session_id = None
    incoming_refresh_token = None

    cookie_val = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if cookie_val and ":" in cookie_val:
        session_id, incoming_refresh_token = cookie_val.split(":", 1)
    elif body and body.session_id and body.refresh_token:
        session_id = body.session_id
        incoming_refresh_token = body.refresh_token

    if not session_id or not incoming_refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Không tìm thấy phiên làm việc để làm mới (thiếu refresh cookie).",
        )

    if request.client:
        client_ip = request.client.host
    else:
        client_ip = None
    ua = request.headers.get("User-Agent")

    res = await auth_service.lam_moi_phien(
        session_id=session_id,
        incoming_refresh_token=incoming_refresh_token,
        ip_address=client_ip,
        user_agent=ua,
    )
    if not res.get("success"):
        xoa_cookie_phien_dang_nhap(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=res.get("error")
        )

    dat_cookie_phien_dang_nhap(
        response, res["session_id"], res["refresh_token"], res.get("access_token")
    )
    return res


# Hàm này dùng để đăng xuất.
@router.post("/logout", name="logout")
async def dang_xuat(
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = None,
    current_user: Optional[Dict[str, Any]] = Depends(lay_tai_khoan_neu_da_dang_nhap),
):
    """Revokes current session and clears HttpOnly refresh cookie."""
    cookie_val = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if current_user and current_user.get("session_id"):
        await auth_repo.thu_hoi_tai_khoan_phien(
            current_user["_id"], current_user["session_id"]
        )
    elif cookie_val and ":" in cookie_val:
        session_id, token = cookie_val.split(":", 1)
        await auth_repo.thu_hoi_theo_lam_moi_token(session_id, token)
    elif body and body.session_id and body.refresh_token:
        await auth_repo.thu_hoi_theo_lam_moi_token(body.session_id, body.refresh_token)

    xoa_cookie_phien_dang_nhap(response)
    return {"success": True, "message": "Đăng xuất thành công."}


# Hàm này dùng để đăng xuất tất cả.
@router.post("/logout-all", name="logout_all")
async def dang_xuat_tat_ca(
    response: Response, current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai)
):
    """Revokes all active sessions for current user."""
    await auth_service.dang_xuat_tat_ca(current_user["_id"])
    xoa_cookie_phien_dang_nhap(response)
    return {"success": True, "message": "Đã đăng xuất khỏi tất cả thiết bị."}


# Hàm này dùng để lấy thông tin của toi.
@router.get("/me", name="get_me")
async def lay_thong_tin_cua_toi(
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
):
    """Fetches currently authenticated user and resolved permissions."""
    # Check if user has linked Google identity
    google_link = await auth_repo.lay_danh_tinh_theo_tai_khoan_va_nha_cung_cap(
        current_user["_id"], "google"
    )

    return {
        "id": current_user["_id"],
        "email": current_user["email"],
        "full_name": current_user.get("full_name"),
        "role": current_user.get("role"),
        "is_verified": current_user.get("is_verified", False),
        "is_poi_owner_verified": current_user.get("is_poi_owner_verified", False),
        "avatar_url": current_user.get("avatar_url"),
        "has_password": bool(current_user.get("password_hash")),
        "is_google_linked": bool(google_link),
        "permissions": current_user.get("permissions", []),
    }


# =============================================================================
# GOOGLE OIDC / OAUTH ENDPOINTS
# =============================================================================


# Hàm này dùng để lấy giao thức và tên miền.
def lay_giao_thuc_va_ten_mien(request: Request) -> tuple[str, str]:
    """Detects scheme and host accounting for Cloudflare / reverse proxy headers."""
    # 1. Host
    host = (
        (
            request.headers.get("x-forwarded-host")
            or request.headers.get("host")
            or (request.url.netloc if request.url else "")
            or "serminar.bkpvp.top"
        )
        .split(",")[0]
        .strip()
    )

    # 2. Scheme
    scheme = "http"
    cf_visitor = request.headers.get("cf-visitor")
    if cf_visitor and "https" in cf_visitor.lower():
        scheme = "https"
    elif request.headers.get("x-forwarded-proto"):
        scheme = request.headers.get("x-forwarded-proto").split(",")[0].strip()
    elif request.url and request.url.scheme:
        scheme = request.url.scheme

    # Cloudflare proxy provides HTTPS. Google OAuth strictly mandates HTTPS for public non-localhost domains.
    if "seminar.bkpvp.top" in host.lower() or "serminar.bkpvp.top" in host.lower():
        scheme = "https"

    return scheme, host


# Hàm này dùng để lấy url gốc của web.
def lay_url_goc_cua_web(request: Request) -> str:
    """Extracts frontend base URL from request origin/referer or falls back to settings."""
    ref = request.headers.get("origin") or request.headers.get("referer")
    if ref:
        parsed = urllib.parse.urlparse(ref)
        if parsed.scheme and parsed.netloc:
            netloc_lower = parsed.netloc.lower()
            if not any(
                blocked in netloc_lower
                for blocked in [
                    "google.com",
                    "accounts.google",
                    "apple.com",
                    "facebook.com",
                ]
            ):
                scheme = parsed.scheme
                if "bkpvp.top" in netloc_lower:
                    scheme = "https"
                return f"{scheme}://{parsed.netloc}"

    scheme, host = lay_giao_thuc_va_ten_mien(request)
    if "seminar.bkpvp.top" in host.lower():
        return "https://seminar.bkpvp.top"
    if "serminar.bkpvp.top" in host.lower():
        return "https://serminar.bkpvp.top"
    if "localhost" in host.lower() or "127.0.0.1" in host.lower():
        return f"{scheme}://{host}"
    return settings.FRONTEND_URL


# Hàm này dùng để lấy url google gói ve.
def lay_url_google_goi_ve(request: Request) -> str:
    """Computes exact Google OAuth redirect URI matching the request context."""
    scheme, host = lay_giao_thuc_va_ten_mien(request)
    if "localhost" in host.lower() or "127.0.0.1" in host.lower():
        return f"{scheme}://{host}/api/v1/auth/google/callback"
    if "seminar.bkpvp.top" in host.lower():
        return "https://seminar.bkpvp.top/api/v1/auth/google/callback"
    if "serminar.bkpvp.top" in host.lower():
        return "https://serminar.bkpvp.top/api/v1/auth/google/callback"
    return settings.GOOGLE_REDIRECT_URI


# Hàm này dùng để google đăng nhập bắt đầu.
@router.get("/google/start", name="google_login_start")
async def google_dang_nhap_bat_dau(
    request: Request, return_to: Optional[str] = Query(default="/client")
):
    """Initiates Google OAuth login transaction and returns auth_url."""
    binding = lay_dau_hieu_trinh_duyet(request)
    fe_base = lay_url_goc_cua_web(request)
    redirect_uri = lay_url_google_goi_ve(request)
    res = await google_auth_service.bat_dau_google_dang_nhap(
        return_to=return_to,
        browser_binding=binding,
        frontend_base_url=fe_base,
        redirect_uri=redirect_uri,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=res.get("error")
        )
    return res


# Hàm này dùng để google đăng nhập chuyển huong.
@router.get("/google/login", name="google_login_redirect")
async def google_dang_nhap_chuyen_huong(
    request: Request, return_to: Optional[str] = Query(default="/client")
):
    """Direct redirect to Google OAuth login page."""
    binding = lay_dau_hieu_trinh_duyet(request)
    fe_base = lay_url_goc_cua_web(request)
    redirect_uri = lay_url_google_goi_ve(request)
    res = await google_auth_service.bat_dau_google_dang_nhap(
        return_to=return_to,
        browser_binding=binding,
        frontend_base_url=fe_base,
        redirect_uri=redirect_uri,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=res.get("error")
        )
    return RedirectResponse(url=res["auth_url"])


# Hàm này dùng để google liên kết bắt đầu.
@router.post("/google/link/start", name="google_link_start")
async def google_lien_ket_bat_dau(
    request: Request,
    body: Optional[GoogleStartRequest] = None,
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
):
    """Initiates Google account linking transaction for logged-in user."""
    binding = lay_dau_hieu_trinh_duyet(request)
    if body:
        return_to = body.return_to
    else:
        return_to = "/account/security"
    session_id = current_user.get("session_id") or ""
    redirect_uri = lay_url_google_goi_ve(request)

    res = await google_auth_service.bat_dau_google_lien_ket(
        user_id=current_user["_id"],
        current_session_id=session_id,
        return_to=return_to,
        browser_binding=binding,
        redirect_uri=redirect_uri,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )
    return res


# Hàm này dùng để google phản hồi.
@router.get("/google/callback", name="google_callback")
async def google_phan_hoi(
    request: Request,
    response: Response,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    """Backend OAuth callback handling from Google redirect."""
    fe_base = lay_url_goc_cua_web(request)
    if fe_base:
        callback_frontend = f"{fe_base.rstrip('/')}/auth/callback"
    else:
        callback_frontend = settings.FRONTEND_CALLBACK_URL

    if error:
        redirect_url = f"{callback_frontend}?error={urllib.parse.quote(error)}"
        return RedirectResponse(url=redirect_url)

    if not code or not state:
        redirect_url = f"{callback_frontend}?error={urllib.parse.quote('Thiếu thông số code hoặc state từ Google.')}"
        return RedirectResponse(url=redirect_url)

    binding = lay_dau_hieu_trinh_duyet(request)
    if request.client:
        client_ip = request.client.host
    else:
        client_ip = None
    ua = request.headers.get("User-Agent")

    res = await google_auth_service.xu_ly_google_phan_hoi(
        code=code,
        state=state,
        browser_binding=binding,
        ip_address=client_ip,
        user_agent=ua,
    )

    # Use saved frontend_base_url if available
    saved_fe = res.get("frontend_base_url")
    if saved_fe:
        callback_frontend = f"{saved_fe.rstrip('/')}/auth/callback"

    if not res.get("success"):
        err_msg = res.get("error", "Đăng nhập Google thất bại.")
        redirect_url = f"{callback_frontend}?error={urllib.parse.quote(err_msg)}"
        return RedirectResponse(url=redirect_url)

    # If this was account linking
    if res.get("linked"):
        return_to = res.get("return_to", "/account/security")
        redirect_url = (
            f"{callback_frontend}?linked=true&return_to={urllib.parse.quote(return_to)}"
        )
        return RedirectResponse(url=redirect_url)

    # Login succeeded: Set HttpOnly refresh cookie
    return_to = res.get("return_to") or "/client"
    if not return_to or return_to in ("/", "/login", "/dashboard", "/pois"):
        return_to = "/client"
    redirect_url = f"{callback_frontend}?return_to={urllib.parse.quote(return_to)}"
    redirect_response = RedirectResponse(url=redirect_url)
    dat_cookie_phien_dang_nhap(
        redirect_response,
        res["session_id"],
        res["refresh_token"],
        res.get("access_token"),
    )
    return redirect_response


# =============================================================================
# PASSWORD RECOVERY & MANAGEMENT ENDPOINTS
# =============================================================================


# Hàm này dùng để quen mật khẩu.
@router.post("/forgot-password", name="forgot_password")
async def quen_mat_khau(req: ForgotPasswordRequest, request: Request):
    await kiem_tra_gioi_han_tan_suat(
        "forgot:"
        + str(request.client.host if request.client else "")
        + ":"
        + req.email.lower(),
        3,
        900,
    )
    """Requests a password reset link. Always returns a generic response."""
    return await password_recovery_service.yeu_cau_mat_khau_dat_lai(req.email)


# Hàm này dùng để đặt lai mật khẩu.
@router.post("/reset-password", name="reset_password")
async def dat_lai_mat_khau(req: ResetPasswordRequest):
    """Resets password using single-use action token."""
    res = await password_recovery_service.dat_lai_mat_khau(req.token, req.new_password)
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )
    return res


# Hàm này dùng để đổi mật khẩu.
@router.post("/change-password", name="change_password")
async def doi_mat_khau(
    req: ChangePasswordRequest,
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
):
    """Changes password for an authenticated user with a password."""
    res = await auth_service.doi_mat_khau(
        user_id=current_user["_id"],
        old_password=req.current_password,
        new_password=req.new_password,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )
    return res


# Hàm này dùng để xác thực lai.
@router.post("/reauthenticate", name="reauthenticate")
async def xac_thuc_lai(
    req: ReauthenticateRequest,
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
):
    """Confirms current password for sensitive actions."""
    res = await auth_service.xac_thuc_lai(current_user["_id"], req.password)
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=res.get("error")
        )
    return res


# =============================================================================
# SESSION MANAGEMENT ENDPOINTS
# =============================================================================


# Hàm này dùng để liệt kê các phiên.
@router.get("/sessions", name="list_sessions")
async def liet_ke_cac_phien(
    current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai),
):
    """Lists all active sessions for current user."""
    sessions = await auth_repo.liet_ke_tai_khoan_dang_hoat_dong_cac_phien(
        current_user["_id"]
    )
    # Format for client
    formatted = []
    for s in sessions:
        formatted.append(
            {
                "id": s["_id"],
                "ip_address": s.get("ip_address"),
                "user_agent": s.get("user_agent"),
                "created_at": s.get("created_at"),
                "last_used_at": s.get("last_used_at"),
                "expires_at": s.get("expires_at"),
            }
        )
    return formatted


# Hàm này dùng để thu hồi phiên api.
@router.delete("/sessions/{session_id}", name="revoke_session_endpoint")
async def thu_hoi_phien_api(
    session_id: str, current_user: Dict[str, Any] = Depends(lay_tai_khoan_hien_tai)
):
    """Revokes a specific session belonging strictly to the current user."""
    success = await auth_service.thu_hoi_tai_khoan_phien(
        current_user["_id"], session_id
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Phiên làm việc không tồn tại hoặc không thuộc quyền sở hữu.",
        )
    return {"success": True, "message": "Thu hồi phiên làm việc thành công."}


# =============================================================================
# TOURIST & OWNER REGISTRATION
# =============================================================================


# Hàm này dùng để đăng ký đủ khách api.
@router.post(
    "/register", status_code=status.HTTP_201_CREATED, name="register_tourist_endpoint"
)
async def dang_ky_du_khach_api(
    req: RegisterTouristRequest, request: Request, response: Response
):
    """Section 4: Tourist user registration (name, email, password, confirm_password, default role 'user')."""
    if request.client:
        client_ip = request.client.host
    else:
        client_ip = None
    ua = request.headers.get("User-Agent")
    guest_cred = req.guest_credential or request.cookies.get("guest_session_credential")

    res = await auth_service.dang_ky_du_khach(
        email=req.email,
        password=req.password,
        confirm_password=req.confirm_password,
        full_name=req.full_name,
        guest_credential=guest_cred,
        ip_address=client_ip,
        user_agent=ua,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )

    if "session_id" in res and "refresh_token" in res:
        dat_cookie_phien_dang_nhap(
            response, res["session_id"], res["refresh_token"], res.get("access_token")
        )
    return res


# Hàm này dùng để đăng ký chủ sạp.
@router.post(
    "/register-owner", status_code=status.HTTP_201_CREATED, name="register_owner"
)
async def dang_ky_chu_sap(req: RegisterOwnerRequest):
    """Public registration for Restaurant / Store Owners (Chủ quán)."""
    res = await auth_service.dang_ky_chu_sap(
        email=req.email,
        password=req.password,
        full_name=req.full_name,
        business_name=req.business_name,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=res.get("error")
        )
    return res
