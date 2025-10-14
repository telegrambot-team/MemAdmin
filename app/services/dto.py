from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.db.models import (
    ChannelAdminRole,
    ChannelStatus,
    MediaType,
    SubmissionStatus,
)


class UserCreate(BaseModel):
    tg_id: int
    username: str | None = None
    first_name: str
    last_name: str | None = None
    is_admin: bool = False


class UserDTO(UserCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class ChannelCreate(BaseModel):
    tg_channel_id: int
    title: str
    owner_user_id: int | None = None
    invite_link: str | None = None
    status: ChannelStatus = ChannelStatus.active


class ChannelDTO(ChannelCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class ChannelAdminCreate(BaseModel):
    channel_id: int
    user_id: int
    role: ChannelAdminRole = ChannelAdminRole.moderator


class ChannelAdminDTO(ChannelAdminCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class DeepLinkCreate(BaseModel):
    channel_id: int
    token: str
    expires_at: datetime | None = None
    usage_limit: int | None = None


class DeepLinkDTO(DeepLinkCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class SubmissionCreate(BaseModel):
    channel_id: int
    submitted_by_user_id: int | None
    media_type: MediaType
    file_id: str
    caption: str | None = None


class SubmissionDTO(SubmissionCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: SubmissionStatus
    moderated_at: datetime | None
    moderated_by: int | None
    created_at: datetime
    updated_at: datetime


class AuditLogCreate(BaseModel):
    entity: str
    action: str
    payload: dict[str, object] | None = None


class AuditLogDTO(AuditLogCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
