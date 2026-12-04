from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utcnow
from app.models.enums import Role, VerificationStatus


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    gender: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    avatar_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    role: Mapped[str] = mapped_column(String(20), default=Role.ENTERPRISE.value, index=True, nullable=False)
    org_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    org_type: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    title: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(20), default=VerificationStatus.UNVERIFIED.value, index=True, nullable=False
    )
    verification_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    enterprise: Mapped["Enterprise | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    team: Mapped["Team | None"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


class Enterprise(Base, TimestampMixin):
    __tablename__ = "enterprises"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    credit_code: Mapped[str] = mapped_column(String(50), unique=True, index=True, default="", nullable=False)
    industry_code: Mapped[str] = mapped_column(String(50), default="", index=True, nullable=False)
    discipline_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    scale: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    main_products: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    tech_directions: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    district: Mapped[str] = mapped_column(String(50), default="浑南区", index=True, nullable=False)
    address: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    contact_name: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="enterprise")


class Team(Base, TimestampMixin):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    school: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    college: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    leader: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    member_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    member_titles: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    intro: Mapped[str] = mapped_column(Text, default="", nullable=False)
    discipline_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="team")


class LoginAttempt(Base):
    """登录失败按账号+时间窗口计数，用于锁定暴力破解。"""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)
