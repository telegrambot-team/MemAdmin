from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class ChannelStatus(StrEnum):
    active = "active"
    inactive = "inactive"
    archived = "archived"


class ChannelAdminRole(StrEnum):
    owner = "owner"
    moderator = "moderator"


class SubmissionStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    published = "published"


class MediaType(StrEnum):
    photo = "photo"
    video = "video"
    animation = "animation"
    document = "document"
    audio = "audio"
    text = "text"


# TODO: ensure that all timestamp rows use timezone-aware types
class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(32), unique=True)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    owned_channels: Mapped[list[Channel]] = relationship(back_populates="owner")
    submissions: Mapped[list[Submission]] = relationship(
        back_populates="submitted_by", foreign_keys="Submission.submitted_by_user_id"
    )
    moderated_submissions: Mapped[list[Submission]] = relationship(
        back_populates="moderated_by_user", foreign_keys="Submission.moderated_by"
    )
    channel_admin_links: Mapped[list[ChannelAdmin]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Channel(Base, TimestampMixin):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tg_channel_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    invite_link: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[ChannelStatus] = mapped_column(
        Enum(ChannelStatus, name="channel_status"),
        default=ChannelStatus.active,
        nullable=False,
    )

    owner: Mapped[User | None] = relationship(back_populates="owned_channels", passive_deletes=True)
    admins: Mapped[list[ChannelAdmin]] = relationship(
        back_populates="channel", cascade="all, delete-orphan"
    )
    deep_links: Mapped[list[DeepLink]] = relationship(
        back_populates="channel", cascade="all, delete-orphan"
    )
    submissions: Mapped[list[Submission]] = relationship(
        back_populates="channel", cascade="all, delete-orphan"
    )


class ChannelAdmin(Base, TimestampMixin):
    __tablename__ = "channel_admins"
    __table_args__ = (UniqueConstraint("channel_id", "user_id", name="uq_channel_admin"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[ChannelAdminRole] = mapped_column(
        Enum(ChannelAdminRole, name="channel_admin_role"),
        default=ChannelAdminRole.moderator,
        nullable=False,
    )

    channel: Mapped[Channel] = relationship(back_populates="admins")
    user: Mapped[User] = relationship(back_populates="channel_admin_links")


class DeepLink(Base, TimestampMixin):
    __tablename__ = "deep_links"
    __table_args__ = (UniqueConstraint("token", name="uq_deep_link_token"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    token: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)

    channel: Mapped[Channel] = relationship(back_populates="deep_links")


class Submission(Base, TimestampMixin):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    submitted_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    media_type: Mapped[MediaType] = mapped_column(
        Enum(MediaType, name="submission_media_type"), nullable=False
    )
    file_id: Mapped[str] = mapped_column(String(512), nullable=False)
    caption: Mapped[str | None] = mapped_column(Text(), nullable=True)
    status: Mapped[SubmissionStatus] = mapped_column(
        Enum(SubmissionStatus, name="submission_status"),
        default=SubmissionStatus.pending,
        nullable=False,
    )
    moderated_at: Mapped[datetime | None] = mapped_column(nullable=True)
    moderated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    channel: Mapped[Channel] = relationship(back_populates="submissions")
    submitted_by: Mapped[User | None] = relationship(
        back_populates="submissions",
        foreign_keys=[submitted_by_user_id],
    )
    moderated_by_user: Mapped[User | None] = relationship(
        back_populates="moderated_submissions",
        foreign_keys=[moderated_by],
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
