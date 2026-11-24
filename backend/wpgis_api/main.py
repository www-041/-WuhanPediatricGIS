from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import JSONResponse

from .routers.api import ApiError, router
from .services.datasets import DatasetService, DatasetUnavailable, Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    app = FastAPI(
        title="武汉市儿科医疗服务时空可达性与资源配置辅助决策系统 API",
        version="0.2.0",
        description="MapGIS交接数据的覆盖率与MCLP接口；合成数据只在明确选择演示模式后开放。",
    )
    app.state.settings = settings
    app.state.dataset_service = DatasetService(settings)
    app.include_router(router)

    @app.exception_handler(ApiError)
    async def api_error_handler(_: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message_zh, "message_zh": exc.message_zh}})

    @app.exception_handler(DatasetUnavailable)
    async def dataset_error_handler(_: Request, exc: DatasetUnavailable):
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message_zh, "message_zh": exc.message_zh}})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(part) for part in error.get("loc", ())), "reason": error.get("msg", "invalid value")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"error": {"code": "INVALID_REQUEST", "message": "Invalid request parameters", "message_zh": "请求参数无效，请检查时间、服务类型、距离阈值和K值。", "details": details}})

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_: Request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            code = exc.detail["code"]
            message = exc.detail.get("message_zh", "请求的资源不存在。")
        else:
            code, message = ("NOT_FOUND", "请求的接口或资源不存在。") if exc.status_code == 404 else ("HTTP_ERROR", "请求无法完成。")
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": message, "message_zh": message}})

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_: Request, __: Exception):
        return JSONResponse(status_code=500, content={"error": {"code": "INTERNAL_ERROR", "message": "Server error", "message_zh": "服务器处理请求时发生错误，请稍后重试。"}})

    return app


app = create_app()
