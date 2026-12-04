from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import Attachment, User
from app.schemas.interaction import AttachmentOut
from app.services import storage

router = APIRouter(prefix="/files", tags=["文件"])


@router.post("/upload", response_model=AttachmentOut, status_code=201, summary="上传图片/附件")
async def upload(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttachmentOut:
    data = await file.read()
    saved = storage.save_bytes(data, file.filename or "file", file.content_type or "")
    item = Attachment(
        user_id=user.id,
        filename=file.filename or "file",
        stored_name=saved["stored_name"],
        url=saved["url"],
        size=saved["size"],
        content_type=file.content_type or "",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return AttachmentOut.model_validate(item)


@router.get("/mine", response_model=list[AttachmentOut], summary="我上传的文件")
def my_files(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[AttachmentOut]:
    rows = (
        db.query(Attachment)
        .filter(Attachment.user_id == user.id)
        .order_by(Attachment.created_at.desc())
        .limit(100)
        .all()
    )
    return [AttachmentOut.model_validate(item) for item in rows]
