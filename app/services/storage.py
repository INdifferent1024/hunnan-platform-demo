from __future__ import annotations

import io
import uuid
from datetime import datetime
from pathlib import Path

from app.core.config import settings
from app.core.errors import BusinessError, ErrorCode

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".bmp",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".txt",
    ".csv",
    ".zip",
    ".rar",
    ".7z",
    ".dwg",
    ".dxf",
    ".mp4",
    ".mov",
    ".mp3",
    ".wav",
}


def _safe_suffix(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise BusinessError(
            ErrorCode.FILE_TYPE_NOT_ALLOWED,
            "不支持的文件类型",
            415,
            {"filename": filename, "allowed": sorted(ALLOWED_EXTENSIONS)},
        )
    return suffix


def _public_url(relative: str) -> str:
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    return f"{base}{settings.FILE_URL_PREFIX}/{relative.lstrip('/')}"


def save_bytes(data: bytes, filename: str, content_type: str = "") -> dict:
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise BusinessError(
            ErrorCode.FILE_TOO_LARGE,
            f"文件不能超过 {settings.MAX_UPLOAD_MB}MB",
            413,
        )
    suffix = _safe_suffix(filename)
    now = datetime.now()
    key = f"{now:%Y/%m}/{uuid.uuid4().hex}{suffix}"

    if settings.STORAGE_BACKEND.lower() == "minio":
        return _save_minio(data, filename, content_type, key)

    target = settings.upload_dir / key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    relative = key.replace("\\", "/")
    return {
        "stored_name": relative,
        "url": _public_url(relative),
        "path": str(target),
        "size": len(data),
    }


def _save_minio(data: bytes, filename: str, content_type: str, key: str) -> dict:
    try:
        from minio import Minio  # type: ignore
    except Exception:
        raise BusinessError(ErrorCode.STORAGE_ERROR, "MinIO 客户端未安装，请改用本地存储", 500)

    try:
        client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE,
        )
        if not client.bucket_exists(settings.MINIO_BUCKET):
            client.make_bucket(settings.MINIO_BUCKET)
        client.put_object(
            settings.MINIO_BUCKET,
            key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type or "application/octet-stream",
        )
        scheme = "https" if settings.MINIO_SECURE else "http"
        public_endpoint = settings.MINIO_PUBLIC_ENDPOINT or settings.MINIO_ENDPOINT
        url = f"{scheme}://{public_endpoint}/{settings.MINIO_BUCKET}/{key}"
        return {"stored_name": key, "url": url, "path": key, "size": len(data)}
    except Exception as exc:  # pragma: no cover - 依赖外部服务
        raise BusinessError(
            ErrorCode.STORAGE_ERROR, "文件上传失败，请稍后重试或联系管理员", 500, {"error": str(exc)}
        )
