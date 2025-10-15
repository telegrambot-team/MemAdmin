from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from app.db.session import UnitOfWork
from app.services import dto


def generate_token(length_bytes: int = 16) -> str:
    """Generate random token suitable for Telegram deep links."""
    return secrets.token_urlsafe(length_bytes)


async def issue_deep_link(
    uow: UnitOfWork,
    channel_id: int,
    *,
    expires_in: timedelta | None = None,
    usage_limit: int | None = None,
) -> dto.DeepLinkDTO:
    """Create a unique deep link token for the specified channel."""
    expires_at: datetime | None = None
    if expires_in is not None:
        expires_at = datetime.now(UTC) + expires_in

    while True:
        token = generate_token()
        existing = await uow.deep_links.get_by_token(token)
        if existing is None:
            return await uow.deep_links.create(
                dto.DeepLinkCreate(
                    channel_id=channel_id,
                    token=token,
                    expires_at=expires_at,
                    usage_limit=usage_limit,
                )
            )

