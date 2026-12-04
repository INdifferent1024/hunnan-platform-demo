from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import api_router
from app.core.cache import cache
from app.core.config import settings
from app.core.errors import BusinessError, business_error_handler
from app.core.config import BASE_DIR
from app.db.seed import seed_all
from app.db.session import SessionLocal, engine, init_db
from app.jobs import scheduler

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("hunnan")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if settings.SEED_ON_STARTUP:
        db = SessionLocal()
        try:
            seed_all(db)
        finally:
            db.close()
    if settings.ENABLE_SCHEDULER:
        scheduler.start()
    logger.info("%s 启动完成，数据库=%s，缓存=%s", settings.APP_NAME, engine.url, cache.backend)
    yield
    if settings.ENABLE_SCHEDULER:
        scheduler.stop()


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "浑南区校企融合优质服务区域平台后端（Python / FastAPI）。\n\n"
        "核心机制：企业需求池 + 高校能力池，按学科编码、产业方向、指标区间三维规则派送；"
        "三轮无人认领转入 AI 池；对接状态按六种状态流转。\n\n"
        "接口文档：/docs（Swagger）、/redoc。"
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Process-Time"],
)

app.add_exception_handler(BusinessError, business_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = []
    for error in exc.errors():
        details.append(
            {
                "loc": [str(part) for part in error.get("loc", [])],
                "msg": error.get("msg", "参数不合法"),
                "type": error.get("type", "validation_error"),
            }
        )
    return JSONResponse(
        status_code=422,
        content={"code": "VALIDATION_ERROR", "message": "请求参数不合法", "details": details},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常 %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR", "message": "服务器内部错误，请稍后重试"},
    )


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time"] = f"{elapsed_ms:.1f}ms"
    if elapsed_ms > 1000:
        logger.warning("慢请求 %s %s %.0fms", request.method, request.url.path, elapsed_ms)
    return response


@app.get("/", tags=["系统"], summary="服务信息 / 前端入口")
def root():
    # 演示部署：根路径返回前端首页；接口信息仍可从 /health 与 /docs 获取。
    index_file = BASE_DIR / "static" / "index.html"
    if index_file.is_file():
        return FileResponse(str(index_file))
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/health",
        "api_prefix": settings.API_V1_PREFIX,
    }


@app.get("/health", tags=["系统"], summary="健康检查")
def health() -> dict:
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "error",
        "cache": cache.backend,
        "storage": settings.STORAGE_BACKEND,
        "scheduler": settings.ENABLE_SCHEDULER,
    }


app.include_router(api_router, prefix=settings.API_V1_PREFIX)

if settings.STORAGE_BACKEND.lower() != "minio":
    app.mount(
        settings.FILE_URL_PREFIX,
        StaticFiles(directory=str(settings.upload_dir)),
        name="uploads",
    )

# 演示部署：由同一个 FastAPI 服务托管前端静态页面。
# 所有 API 路由均在此挂载之前注册，因此 /api、/docs、/health 优先匹配。
STATIC_DIR = BASE_DIR / "static"
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="frontend")
