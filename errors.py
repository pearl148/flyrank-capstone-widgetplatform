
class AppError(Exception):
    status_code = 400

    def __init__(self, detail: str, headers: dict | None = None):
        super().__init__(detail)
        self.detail = detail
        self.headers = headers


class Unauthorized(AppError):
    status_code = 401


class NotFound(AppError):
    status_code = 404


class Conflict(AppError):
    status_code = 409


class Invalid(AppError):
    status_code = 422


class RateLimited(AppError):
    status_code = 429

    def __init__(self, retry_after: int):
        super().__init__(
            "Too many requests. Please try again later.",
            {"Retry-After": str(retry_after)},
        )