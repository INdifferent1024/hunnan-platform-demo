from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """平台配置。所有项均可通过 .env 或环境变量覆盖。"""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------- 基础 ----------
    APP_NAME: str = "浑南区校企融合优质服务区域平台"
    APP_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    PUBLIC_BASE_URL: str = "http://127.0.0.1:8000"
    CORS_ORIGINS: str = "*"

    # ---------- 安全 ----------
    SECRET_KEY: str = "hunnan-platform-change-this-secret-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7
    PASSWORD_MIN_LENGTH: int = 8
    LOGIN_MAX_FAILURES: int = 8
    LOGIN_LOCK_MINUTES: int = 15

    # ---------- 数据库 ----------
    # 默认 SQLite，生产可切 MySQL：
    # mysql+pymysql://user:password@127.0.0.1:3306/hunnan_platform?charset=utf8mb4
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'data' / 'platform.db').as_posix()}"
    DB_ECHO: bool = False

    # ---------- 缓存（可选 Redis，未配置时用进程内缓存） ----------
    REDIS_URL: str = ""
    CACHE_TTL_SECONDS: int = 300

    # ---------- 文件存储（local | minio） ----------
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_DIR: str = str(BASE_DIR / "storage")
    FILE_URL_PREFIX: str = "/uploads"
    MAX_UPLOAD_MB: int = 10
    MINIO_ENDPOINT: str = "127.0.0.1:9000"
    MINIO_PUBLIC_ENDPOINT: str = ""
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "hunnan-platform"
    MINIO_SECURE: bool = False

    # ---------- 短信验证码 ----------
    SMS_PROVIDER: str = "mock"  # mock：开发环境直接返回验证码
    SMS_CODE_TTL_SECONDS: int = 300
    SMS_RESEND_INTERVAL_SECONDS: int = 60

    # ---------- 派送引擎 ----------
    DISPATCH_BATCH_SIZE: int = 10
    DISPATCH_MAX_ROUNDS: int = 3
    DISPATCH_EXPIRE_HOURS: int = 48
    DISPATCH_MIN_SCORE: float = 0.45
    DISPATCH_TOP_PER_TEAM: int = 1
    AI_POOL_BATCH_SIZE: int = 5
    AI_POOL_COOLDOWN_DAYS: int = 7
    ENABLE_SCHEDULER: bool = False
    SCHEDULER_INTERVAL_SECONDS: int = 600

    # ---------- 种子数据 ----------
    SEED_ON_STARTUP: bool = True
    SEED_ADMIN_PHONE: str = "13800000000"
    SEED_ADMIN_PASSWORD: str = "Admin@123456"
    SEED_DEMO_PASSWORD: str = "Demo@123456"

    @property
    def cors_origin_list(self) -> list[str]:
        raw = (self.CORS_ORIGINS or "*").strip()
        if raw == "*":
            return ["*"]
        return [item.strip() for item in raw.split(",") if item.strip()]

    @property
    def upload_dir(self) -> Path:
        path = Path(self.LOCAL_STORAGE_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
