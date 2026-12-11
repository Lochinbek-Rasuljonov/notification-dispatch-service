"""Rendering templates and sending a message over each channel."""
import asyncio
import logging
import os
import re
import smtplib
from email.message import EmailMessage

import httpx
from httpx_secure import SSRFProtectionError, httpx_ssrf_protection

log = logging.getLogger(__name__)

PLACEHOLDER = re.compile(r"{{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*}}")


class DeliveryError(Exception):
    pass


def render_template(template: str, context: dict) -> str:
    """Replace {{ name }} with context["name"]; unknown placeholders become empty.

    Values are inserted as they are, never read as regex, so backslashes and $ are safe.
    """
    return PLACEHOLDER.sub(lambda m: str(context.get(m.group(1), "")), template)


async def send_webhook(recipient: str, subject: str, body: str) -> None:
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False, trust_env=False) as client:
        if os.getenv("ALLOW_PRIVATE_WEBHOOKS") != "1":
            # Looking the host up here and again while connecting would leave a gap in which its
            # DNS record can change. This checks the very address the connection goes to.
            httpx_ssrf_protection(client)
        try:
            response = await client.post(recipient, json={"subject": subject, "body": body})
        except SSRFProtectionError as e:
            raise DeliveryError("Webhook host points to a private or local address") from e
        except httpx.HTTPError as e:
            raise DeliveryError(f"Webhook request failed: {e}") from e
    if response.status_code >= 400:
        raise DeliveryError(f"Webhook answered HTTP {response.status_code}")


def _send_smtp(recipient: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = os.getenv("SMTP_FROM", "notifications@example.com")
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    host, port = os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        if os.getenv("SMTP_STARTTLS", "1") == "1":
            smtp.starttls()
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
        smtp.send_message(message)


async def send_email(recipient: str, subject: str, body: str) -> None:
    if not os.getenv("SMTP_HOST"):
        # No mail server configured: the message is written to the worker log instead
        log.info("EMAIL (console backend) to=%s subject=%r body=%r", recipient, subject, body)
        return
    try:
        await asyncio.to_thread(_send_smtp, recipient, subject, body)
    except (OSError, smtplib.SMTPException) as e:
        raise DeliveryError(f"SMTP delivery failed: {e}") from e


async def send_sms(recipient: str, subject: str, body: str) -> None:
    gateway = os.getenv("SMS_GATEWAY_URL")
    if not gateway:
        # No SMS provider configured: the message is written to the worker log instead
        log.info("SMS (console backend) to=%s body=%r", recipient, body)
        return
    headers = {"Authorization": f"Bearer {os.environ['SMS_GATEWAY_TOKEN']}"} if os.getenv("SMS_GATEWAY_TOKEN") else {}
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            response = await client.post(gateway, json={"to": recipient, "text": body}, headers=headers)
        except httpx.HTTPError as e:
            raise DeliveryError(f"SMS gateway request failed: {e}") from e
    if response.status_code >= 400:
        raise DeliveryError(f"SMS gateway answered HTTP {response.status_code}")


SENDERS = {"email": send_email, "sms": send_sms, "webhook": send_webhook}
