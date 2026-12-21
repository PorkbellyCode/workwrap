import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


async def send_admin_mail(subject: str, text: str) -> None:
    """관리자에게 알림 메일(Resend REST). 실패해도 호출한 동작을 막지 않는다."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.auth_resend_key}"},
                json={
                    "from": settings.auth_email_from,
                    "to": settings.admin_email,
                    "subject": subject,
                    "text": text,
                },
            )
    except Exception:
        logger.exception("admin mail failed")
