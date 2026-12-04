from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"          # 科技园管理员
    ENTERPRISE = "enterprise"  # 企业用户
    TEAM = "team"            # 高校团队


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class AuditStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class DemandStatus(StrEnum):
    """需求生命周期：前六个是方案要求的业务状态，其余为发布/审核过程态。"""

    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    REJECTED = "rejected"
    PENDING_DISPATCH = "pending_dispatch"  # 待派送
    DISPATCHED = "dispatched"              # 已派送
    CLAIMED = "claimed"                    # 已认领
    NEGOTIATING = "negotiating"            # 洽谈中
    SIGNED = "signed"                      # 已签约
    COMPLETED = "completed"                # 已结题
    OFFLINE = "offline"                    # 已下架


class PublishMode(StrEnum):
    PUBLIC = "public"          # 公开发布
    DISCIPLINE = "discipline"  # 定向学科
    TEAM = "team"              # 指定团队


class DispatchStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"
    CLOSED = "closed"


class DispatchChannel(StrEnum):
    RULE = "rule"
    AI = "ai"


class DockingStatus(StrEnum):
    CLAIMED = "claimed"          # 已认领
    NEGOTIATING = "negotiating"  # 洽谈中
    SIGNED = "signed"            # 已签约
    COMPLETED = "completed"      # 已结题


class AppointmentStatus(StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    DONE = "done"


class TargetType(StrEnum):
    DEMAND = "demand"
    ACHIEVEMENT = "achievement"
    CAPABILITY = "capability"


class CodeDimension(StrEnum):
    DISCIPLINE = "discipline"  # 学科门类
    INDUSTRY = "industry"      # 浑南主导产业
    CROSS = "cross"            # 交叉编码


class NotificationType(StrEnum):
    SYSTEM = "system"
    AUDIT = "audit"
    DISPATCH = "dispatch"
    DOCKING = "docking"
    VERIFICATION = "verification"


DEMAND_STATUS_LABELS: dict[str, str] = {
    DemandStatus.DRAFT: "草稿",
    DemandStatus.PENDING_REVIEW: "待审核",
    DemandStatus.REJECTED: "已退回",
    DemandStatus.PENDING_DISPATCH: "待派送",
    DemandStatus.DISPATCHED: "已派送",
    DemandStatus.CLAIMED: "已认领",
    DemandStatus.NEGOTIATING: "洽谈中",
    DemandStatus.SIGNED: "已签约",
    DemandStatus.COMPLETED: "已结题",
    DemandStatus.OFFLINE: "已下架",
}

AUDIT_STATUS_LABELS: dict[str, str] = {
    AuditStatus.DRAFT: "草稿",
    AuditStatus.PENDING: "待审核",
    AuditStatus.APPROVED: "已通过",
    AuditStatus.REJECTED: "已退回",
}

DISPATCH_STATUS_LABELS: dict[str, str] = {
    DispatchStatus.PENDING: "待响应",
    DispatchStatus.ACCEPTED: "已认领",
    DispatchStatus.DECLINED: "已拒绝",
    DispatchStatus.EXPIRED: "已过期",
    DispatchStatus.CLOSED: "已关闭",
}

DOCKING_STATUS_LABELS: dict[str, str] = {
    DockingStatus.CLAIMED: "已认领",
    DockingStatus.NEGOTIATING: "洽谈中",
    DockingStatus.SIGNED: "已签约",
    DockingStatus.COMPLETED: "已结题",
}

ROLE_LABELS: dict[str, str] = {
    Role.ADMIN: "科技园管理员",
    Role.ENTERPRISE: "企业用户",
    Role.TEAM: "高校团队",
}

VERIFICATION_STATUS_LABELS: dict[str, str] = {
    VerificationStatus.UNVERIFIED: "未认证",
    VerificationStatus.PENDING: "认证中",
    VerificationStatus.VERIFIED: "已认证",
    VerificationStatus.REJECTED: "认证退回",
}
