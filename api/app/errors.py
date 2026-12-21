from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def error_response(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return error_response(exc.code, exc.message, exc.status)

    # FastAPI 기본 422 형식이 클라이언트로 나가지 않게 공통 포맷으로 바꾼다.
    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, __: RequestValidationError):
        return error_response("INVALID_REQUEST", "요청 형식이 올바르지 않습니다.", 400)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return error_response("NOT_FOUND", "찾을 수 없습니다.", 404)
        if exc.status_code == 405:
            return error_response("METHOD_NOT_ALLOWED", "허용되지 않은 메서드입니다.", 405)
        return error_response("HTTP_ERROR", str(exc.detail), exc.status_code)
