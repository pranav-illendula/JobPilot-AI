"""Gmail API delivery client for consolidated daily reports and failure alerts."""

from __future__ import annotations

import base64
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from app.utils.logging import get_logger
from app.utils.retry import retry_with_backoff

logger = get_logger("integrations.gmail")


class GmailSender:
    """Sends consolidated daily HTML + plain-text reports via Gmail API."""

    def __init__(self, gmail_service: Any, sender_email: str = "me") -> None:
        self.gmail = gmail_service
        self.sender_email = sender_email

    @retry_with_backoff(max_attempts=3, base_delay=2.0)
    def send_email(
        self,
        recipient: str,
        subject: str,
        plain_body: str,
        html_body: str,
    ) -> str:
        """Send an email and return the Gmail message ID."""
        msg = MIMEMultipart("alternative")
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.attach(MIMEText(plain_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        raw_bytes = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        result = (
            self.gmail.users()
            .messages()
            .send(userId=self.sender_email, body={"raw": raw_bytes})
            .execute()
        )
        msg_id = result.get("id", "")
        logger.info("Sent email '%s' to %s (Gmail ID: %s)", subject, recipient, msg_id)
        return msg_id
