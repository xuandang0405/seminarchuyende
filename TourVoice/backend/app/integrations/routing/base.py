"""Protocol definition for Routing Providers."""

from app.schemas.routing import RouteResultDTO, TravelMode


class RoutingError(Exception):
    """Base exception for routing failures."""

    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(self, message: str, code: str = "ROUTING_ERROR"):
        super().__init__(message)
        self.message = message
        self.code = code


class RouteNotFoundError(RoutingError):
    """Raised when no traversable route is found between origin and destination."""

    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(self, message: str = "Không tìm thấy tuyến đường giữa hai điểm này."):
        super().__init__(message, code="ROUTE_NOT_FOUND")


class RoutingUnavailableError(RoutingError):
    """Raised when the routing backend provider is unreachable, timed out, or rate limited."""

    # Hàm này dùng để khởi tạo các dữ liệu cần dùng cho đối tượng này.
    def __init__(
        self,
        message: str = "Dịch vụ chỉ đường hiện không khả dụng. Vui lòng thử lại sau.",
    ):
        super().__init__(message, code="ROUTING_UNAVAILABLE")


class RoutingProvider:
    """Abstract interface for pluggable routing engines (OSRM, Valhalla, GraphHopper)."""

    # Hàm này dùng để tìm đường đi.
    async def tim_duong_di(
        self,
        origin,  # (latitude, longitude)
        destination,  # (latitude, longitude)
        mode=TravelMode.WALKING,
        locale: str = "vi",
        alternatives: bool = False,
    ):
        """Calculates a route between origin and destination.

        Returns:
            RouteResultDTO: normalized route geometry, distance, duration, steps.

        Raises:
            RouteNotFoundError: if no traversable path exists.
            RoutingUnavailableError: on network, timeout, or provider failure.
        """
        raise NotImplementedError("Dịch vụ bản đồ phải viết hàm tìm đường.")

    # Hàm này dùng để tìm duong qua các diem.
    async def tim_duong_qua_cac_diem(
        self,
        points,
        mode=TravelMode.WALKING,
        locale: str = "vi",
    ):
        """Calculate one route through the supplied stops in order."""
        raise NotImplementedError(
            "Dịch vụ bản đồ phải viết hàm tìm đường qua nhiều điểm."
        )
