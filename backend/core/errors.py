from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.logging_config import trace_id_var

logger = logging.getLogger("looptalr.errors")


class AppError(Exception):
    """Domain error with localized EN/VI messages and actionable suggestions."""

    def __init__(
        self,
        error_code: str,
        status_code: int = 400,
        message_en: str = "An error occurred.",
        message_vi: str = "Đã xảy ra lỗi.",
        suggestion_en: str = "Please try again or inspect the diagnostic log.",
        suggestion_vi: str = "Vui lòng thử lại hoặc kiểm tra nhật ký chẩn đoán.",
        details: Any = None,
    ) -> None:
        super().__init__(message_en)
        self.error_code = error_code
        self.status_code = status_code
        self.message_en = message_en
        self.message_vi = message_vi
        self.suggestion_en = suggestion_en
        self.suggestion_vi = suggestion_vi
        self.details = details


class TraceIdMiddleware:
    """Pure ASGI middleware that assigns a trace_id per request and sets X-Trace-Id header."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming_trace = None
        for key, value in scope.get("headers", []):
            if key.lower() == b"x-trace-id":
                incoming_trace = value.decode("latin-1").strip()
                break

        trace_id = incoming_trace or uuid4().hex[:12]
        token = trace_id_var.set(trace_id)

        async def send_with_trace(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-trace-id", trace_id.encode("latin-1")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_trace)
        finally:
            trace_id_var.reset(token)


def build_error_payload(
    *,
    error_code: str,
    message_en: str,
    message_vi: str,
    suggestion_en: str,
    suggestion_vi: str,
    trace_id: str,
    details: Any = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "error_code": error_code,
        "message_en": message_en,
        "message_vi": message_vi,
        "suggestion": suggestion_en,
        "suggestion_en": suggestion_en,
        "suggestion_vi": suggestion_vi,
        "trace_id": trace_id,
    }
    if details is not None:
        payload["details"] = details
    return payload


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        trace_id = trace_id_var.get("-")
        if exc.status_code >= 500:
            logger.error("AppError %s on %s %s: %s", exc.error_code, request.method, request.url.path, exc.message_en)
        else:
            logger.warning("AppError %s on %s %s: %s", exc.error_code, request.method, request.url.path, exc.message_en)
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                error_code=exc.error_code,
                message_en=exc.message_en,
                message_vi=exc.message_vi,
                suggestion_en=exc.suggestion_en,
                suggestion_vi=exc.suggestion_vi,
                trace_id=trace_id,
                details=exc.details,
            ),
            headers={"X-Trace-Id": trace_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        trace_id = trace_id_var.get("-")
        logger.warning("Validation error on %s %s: %s", request.method, request.url.path, exc.errors())
        return JSONResponse(
            status_code=422,
            content=build_error_payload(
                error_code="VALIDATION_ERROR",
                message_en="Invalid request parameters.",
                message_vi="Tham số yêu cầu không hợp lệ.",
                suggestion_en="Check the highlighted input fields and try again.",
                suggestion_vi="Kiểm tra lại các trường dữ liệu đã nhập và thử lại.",
                trace_id=trace_id,
                details=exc.errors(),
            ),
            headers={"X-Trace-Id": trace_id},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        trace_id = trace_id_var.get("-")
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                error_code=f"HTTP_{exc.status_code}",
                message_en=str(exc.detail or "HTTP error"),
                message_vi=str(exc.detail or "Lỗi HTTP"),
                suggestion_en="Verify the request URL and try again.",
                suggestion_vi="Kiểm tra lại đường dẫn yêu cầu và thử lại.",
                trace_id=trace_id,
            ),
            headers={"X-Trace-Id": trace_id},
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        trace_id = trace_id_var.get("-")
        logger.exception("Unhandled exception on %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=build_error_payload(
                error_code="INTERNAL_SERVER_ERROR",
                message_en="An unexpected internal error occurred.",
                message_vi="Đã xảy ra lỗi hệ thống ngoài ý muốn.",
                suggestion_en="Copy the Diagnostic ID and check looptalr.log for details.",
                suggestion_vi="Sao chép Mã chẩn đoán (Diagnostic ID) và kiểm tra tệp looptalr.log.",
                trace_id=trace_id,
            ),
            headers={"X-Trace-Id": trace_id},
        )
