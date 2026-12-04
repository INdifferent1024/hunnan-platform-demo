from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import client_ip, get_current_user
from app.core.config import settings
from app.core.errors import BusinessError, ErrorCode
from app.core.security import (
    create_access_token,
    generate_sms_code,
    hash_password,
    verify_password,
)
from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    Enterprise,
    LoginAttempt,
    Role,
    SmsCode,
    Team,
    User,
    VerificationStatus,
)
from app.schemas.auth import (
    ChangePasswordIn,
    LoginIn,
    RegisterIn,
    ResetPasswordIn,
    SmsLoginIn,
    SmsSendIn,
    SmsSendOut,
    TokenOut,
)
from app.schemas.common import MessageOut
from app.schemas.user import UserOut, VerificationIn
from app.services.notification_service import notify_admins

router = APIRouter(prefix="/auth", tags=["认证与账号"])


def _code_hash(phone: str, code: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"), f"{phone}:{code}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _issue_token(user: User) -> TokenOut:
    token = create_access_token(user.id, user.role)
    return TokenOut(
        access_token=token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserOut.model_validate(user),
    )


def _send_code(db: Session, phone: str, scene: str) -> str:
    now = utcnow()
    last = (
        db.query(SmsCode)
        .filter(SmsCode.phone == phone, SmsCode.scene == scene)
        .order_by(SmsCode.created_at.desc())
        .first()
    )
    if last and (now - last.created_at).total_seconds() < settings.SMS_RESEND_INTERVAL_SECONDS:
        wait = int(settings.SMS_RESEND_INTERVAL_SECONDS - (now - last.created_at).total_seconds())
        raise BusinessError(
            ErrorCode.SMS_TOO_FREQUENT, f"发送过于频繁，请 {max(wait, 1)} 秒后再试", 429, {"retry_after": wait}
        )

    # 旧验证码立即失效
    db.query(SmsCode).filter(
        SmsCode.phone == phone, SmsCode.scene == scene, SmsCode.used.is_(False)
    ).update({SmsCode.used: True})

    code = generate_sms_code()
    db.add(
        SmsCode(
            phone=phone,
            scene=scene,
            code_hash=_code_hash(phone, code),
            expires_at=now + timedelta(seconds=settings.SMS_CODE_TTL_SECONDS),
        )
    )
    db.commit()
    return code


def _verify_code(db: Session, phone: str, scene: str, code: str) -> None:
    now = utcnow()
    item = (
        db.query(SmsCode)
        .filter(SmsCode.phone == phone, SmsCode.scene == scene, SmsCode.used.is_(False))
        .order_by(SmsCode.created_at.desc())
        .first()
    )
    if not item:
        raise BusinessError(ErrorCode.SMS_CODE_INVALID, "请先获取验证码", 400)
    if item.expires_at < now:
        raise BusinessError(ErrorCode.SMS_CODE_EXPIRED, "验证码已过期，请重新获取", 400)
    if item.attempts >= 5:
        raise BusinessError(ErrorCode.SMS_CODE_INVALID, "验证码错误次数过多，请重新获取", 400)
    if not hmac.compare_digest(item.code_hash, _code_hash(phone, code)):
        item.attempts += 1
        db.commit()
        raise BusinessError(ErrorCode.SMS_CODE_INVALID, "验证码不正确", 400)
    item.used = True
    db.flush()


@router.post("/sms/send", response_model=SmsSendOut, summary="发送手机验证码")
def send_sms(payload: SmsSendIn, db: Session = Depends(get_db)) -> SmsSendOut:
    if payload.scene == "register":
        exists = db.query(User.id).filter(User.phone == payload.phone).first()
        if exists:
            raise BusinessError(ErrorCode.PHONE_EXISTS, "该手机号已注册，请直接登录", 409)
    if payload.scene in ("login", "reset"):
        user = db.query(User).filter(User.phone == payload.phone).first()
        if not user:
            raise BusinessError(ErrorCode.NOT_FOUND, "该手机号尚未注册", 404)

    code = _send_code(db, payload.phone, payload.scene)
    expose = settings.DEBUG or settings.SMS_PROVIDER == "mock"
    return SmsSendOut(
        message="验证码已发送",
        expires_in=settings.SMS_CODE_TTL_SECONDS,
        dev_code=code if expose else None,
    )


@router.post("/register", response_model=TokenOut, status_code=201, summary="注册企业/高校团队账号")
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> TokenOut:
    if db.query(User.id).filter(User.phone == payload.phone).first():
        raise BusinessError(ErrorCode.PHONE_EXISTS, "该手机号已注册", 409)

    _verify_code(db, payload.phone, "register", payload.code)

    role = payload.role
    if role == Role.ENTERPRISE:
        if len(payload.org_name.strip()) < 2:
            raise BusinessError(ErrorCode.VALIDATION_ERROR, "请填写企业全称", 422, {"field": "org_name"})
    elif role == Role.TEAM:
        if len(payload.school.strip()) < 2:
            raise BusinessError(ErrorCode.VALIDATION_ERROR, "请填写所属高校", 422, {"field": "school"})
        if len(payload.team_name.strip()) < 2:
            raise BusinessError(ErrorCode.VALIDATION_ERROR, "请填写团队名称", 422, {"field": "team_name"})
    else:
        raise BusinessError(ErrorCode.VALIDATION_ERROR, "只能注册企业或高校团队账号", 422)

    user = User(
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        name=payload.name,
        email=payload.email,
        role=role,
        org_name=payload.org_name if role == Role.ENTERPRISE else payload.school,
        org_type="企业" if role == Role.ENTERPRISE else "高校",
        verification_status=VerificationStatus.PENDING.value,
    )
    db.add(user)
    db.flush()

    if role == Role.ENTERPRISE:
        db.add(
            Enterprise(
                user_id=user.id,
                name=payload.org_name.strip(),
                credit_code=payload.credit_code.strip(),
                industry_code=payload.industry_code,
                discipline_codes=payload.discipline_codes or [],
                scale=payload.scale,
                main_products=payload.main_products,
                tech_directions=payload.tech_directions,
                district=payload.district or "浑南区",
                contact_name=payload.name,
                contact_phone=payload.phone,
            )
        )
    else:
        db.add(
            Team(
                user_id=user.id,
                name=payload.team_name.strip(),
                school=payload.school.strip(),
                college=payload.college.strip(),
                leader=payload.leader or payload.name,
                intro="",
            )
        )

    notify_admins(
        db,
        "新的机构认证待审核",
        f"{payload.name}（{user.org_name}）提交了{user.org_type}认证。",
        "verification",
        "/admin/verifications",
    )
    db.commit()
    db.refresh(user)
    return _issue_token(user)


@router.post("/login", response_model=TokenOut, summary="账号密码登录")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    user = db.query(User).filter(User.phone == payload.phone).first()
    now = utcnow()
    if not user:
        db.add(LoginAttempt(phone=payload.phone, success=False, ip=client_ip(request)))
        db.commit()
        raise BusinessError(ErrorCode.LOGIN_FAILED, "手机号或密码不正确", 401)
    if user.locked_until and user.locked_until > now:
        raise BusinessError(ErrorCode.ACCOUNT_LOCKED, "账号暂时锁定，请稍后再试", 423)

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_count += 1
        db.add(LoginAttempt(phone=payload.phone, success=False, ip=client_ip(request)))
        if user.failed_login_count >= settings.LOGIN_MAX_FAILURES:
            user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
            user.failed_login_count = 0
        db.commit()
        raise BusinessError(ErrorCode.LOGIN_FAILED, "手机号或密码不正确", 401)
    if not user.is_active:
        raise BusinessError(ErrorCode.ACCOUNT_DISABLED, "账号已被停用，请联系科技园", 403)

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    db.add(LoginAttempt(phone=payload.phone, success=True, ip=client_ip(request)))
    db.commit()
    db.refresh(user)
    return _issue_token(user)


@router.post("/login/sms", response_model=TokenOut, summary="手机验证码登录")
def login_sms(payload: SmsLoginIn, db: Session = Depends(get_db)) -> TokenOut:
    user = db.query(User).filter(User.phone == payload.phone).first()
    if not user:
        raise BusinessError(ErrorCode.LOGIN_FAILED, "该手机号尚未注册", 401)
    if not user.is_active:
        raise BusinessError(ErrorCode.ACCOUNT_DISABLED, "账号已被停用，请联系科技园", 403)
    _verify_code(db, payload.phone, "login", payload.code)
    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)
    return _issue_token(user)


@router.post("/password/reset", response_model=MessageOut, summary="验证码重置密码")
def reset_password(payload: ResetPasswordIn, db: Session = Depends(get_db)) -> MessageOut:
    user = db.query(User).filter(User.phone == payload.phone).first()
    if not user:
        raise BusinessError(ErrorCode.NOT_FOUND, "该手机号尚未注册", 404)
    _verify_code(db, payload.phone, "reset", payload.code)
    user.password_hash = hash_password(payload.new_password)
    user.failed_login_count = 0
    user.locked_until = None
    db.commit()
    return MessageOut(message="密码已重置，请使用新密码登录")


@router.post("/password/change", response_model=MessageOut, summary="修改密码")
def change_password(
    payload: ChangePasswordIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageOut:
    if not verify_password(payload.old_password, user.password_hash):
        raise BusinessError(ErrorCode.LOGIN_FAILED, "原密码不正确", 400)
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return MessageOut(message="密码已修改")


@router.get("/me", response_model=UserOut, summary="当前登录用户")
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/verification", response_model=UserOut, summary="提交机构认证")
def submit_verification(
    payload: VerificationIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    if user.role == Role.ADMIN:
        raise BusinessError(ErrorCode.VALIDATION_ERROR, "管理员无需机构认证", 422)
    if user.role == Role.ENTERPRISE:
        enterprise = db.query(Enterprise).filter(Enterprise.user_id == user.id).first()
        if not enterprise:
            raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善企业信息", 400)
        if payload.credit_code:
            enterprise.credit_code = payload.credit_code.strip()
        user.verification_note = payload.note
    elif user.role == Role.TEAM:
        team = db.query(Team).filter(Team.user_id == user.id).first()
        if not team:
            raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善团队信息", 400)
        if payload.school:
            team.school = payload.school.strip()
        if payload.college:
            team.college = payload.college.strip()
        user.verification_note = payload.note
    user.verification_status = VerificationStatus.PENDING.value
    notify_admins(
        db,
        "机构认证待审核",
        f"{user.name}（{user.org_name}）重新提交了认证材料。",
        "verification",
        "/admin/verifications",
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/logout", response_model=MessageOut, summary="退出登录")
def logout() -> MessageOut:
    return MessageOut(message="已退出登录，请删除本地令牌")
