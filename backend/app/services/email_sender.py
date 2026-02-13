"""
Email sending service supporting SMTP and Mailgun API delivery.

Handles message composition, tracking pixel/link injection, account rotation,
and daily send limits for cold email campaigns.
"""

import base64
import logging
import re
import uuid
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, List, Optional

import aiosmtplib
import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.email_account import EmailAccount

logger = logging.getLogger(__name__)

# SMTP server defaults for common providers
SMTP_PROVIDERS: Dict[str, Dict] = {
    "gmail": {"host": "smtp.gmail.com", "port": 587, "use_tls": False, "start_tls": True},
    "outlook": {"host": "smtp.office365.com", "port": 587, "use_tls": False, "start_tls": True},
    "zoho": {"host": "smtp.zoho.com", "port": 465, "use_tls": True, "start_tls": False},
    "yahoo": {"host": "smtp.mail.yahoo.com", "port": 465, "use_tls": True, "start_tls": False},
    "custom": {},
}


class EmailSenderService:
    """Handles all email sending via SMTP and Mailgun API."""

    async def send_email(
        self,
        account: EmailAccount,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: str,
        tracking_id: Optional[str] = None,
        campaign_contact_id: Optional[str] = None,
        custom_headers: Optional[Dict[str, str]] = None,
    ) -> Dict:
        """Send an email via the appropriate method based on account provider.

        Injects tracking pixel and rewrites links for click tracking when a
        tracking_id is supplied. Adds List-Unsubscribe header automatically.

        Args:
            account: The EmailAccount used for sending.
            to_email: Recipient email address.
            subject: Email subject line.
            body_html: HTML body content.
            body_text: Plain-text body content.
            tracking_id: Optional tracking ID for open/click tracking.
            campaign_contact_id: Optional campaign contact reference.
            custom_headers: Optional additional MIME headers.

        Returns:
            Dict with keys: success (bool), message_id (str|None), error (str|None).
        """
        headers = custom_headers.copy() if custom_headers else {}

        # Add List-Unsubscribe header
        unsubscribe_url = (
            f"{settings.TRACKING_DOMAIN}/unsubscribe/{campaign_contact_id}"
            if campaign_contact_id
            else f"{settings.TRACKING_DOMAIN}/unsubscribe"
        )
        headers["List-Unsubscribe"] = f"<{unsubscribe_url}>"
        headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"

        # Inject tracking if tracking_id is provided
        if tracking_id:
            body_html = self.inject_tracking_pixel(body_html, tracking_id)
            body_html = self.wrap_links_for_tracking(body_html, tracking_id)

        # Add a custom header to tie back to the campaign contact
        if campaign_contact_id:
            headers["X-Campaign-Contact-ID"] = campaign_contact_id

        try:
            provider = (account.provider or "custom").lower()
            if provider == "mailgun":
                result = await self.send_via_mailgun(
                    account, to_email, subject, body_html, body_text, headers
                )
            else:
                result = await self.send_via_smtp(
                    account, to_email, subject, body_html, body_text, headers
                )
            return result
        except Exception as exc:
            logger.exception("Failed to send email from %s to %s", account.email, to_email)
            return {"success": False, "message_id": None, "error": str(exc)}

    async def send_via_smtp(
        self,
        account: EmailAccount,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict:
        """Send an email via SMTP using aiosmtplib.

        Automatically selects TLS vs STARTTLS based on port and provider.

        Args:
            account: The EmailAccount with SMTP credentials.
            to_email: Recipient email address.
            subject: Email subject line.
            body_html: HTML body.
            body_text: Plain-text body.
            headers: Optional extra MIME headers.

        Returns:
            Dict with success, message_id, and error fields.
        """
        headers = headers or {}

        # Build MIME message
        msg = MIMEMultipart("alternative")
        msg["From"] = f"{account.from_name} <{account.email}>" if account.from_name else account.email
        msg["To"] = to_email
        msg["Subject"] = subject
        msg["Message-ID"] = f"<{uuid.uuid4()}@{account.email.split('@')[1]}>"

        for key, value in headers.items():
            msg[key] = value

        # Attach plain text first, then HTML (email clients prefer last part)
        msg.attach(MIMEText(body_text, "plain", "utf-8"))
        msg.attach(MIMEText(body_html, "html", "utf-8"))

        # Determine SMTP settings
        provider = (account.provider or "custom").lower()
        provider_config = SMTP_PROVIDERS.get(provider, {})

        smtp_host = account.smtp_host or provider_config.get("host", "")
        smtp_port = account.smtp_port or provider_config.get("port", 587)
        use_tls = provider_config.get("use_tls", smtp_port == 465)
        start_tls = provider_config.get("start_tls", smtp_port == 587)

        try:
            smtp = aiosmtplib.SMTP(
                hostname=smtp_host,
                port=smtp_port,
                use_tls=use_tls,
                timeout=30,
            )
            await smtp.connect()

            if start_tls and not use_tls:
                await smtp.starttls()

            await smtp.login(account.smtp_username or account.email, account.smtp_password)
            await smtp.send_message(msg)
            await smtp.quit()

            message_id = msg["Message-ID"]
            logger.info("SMTP email sent from %s to %s [%s]", account.email, to_email, message_id)
            return {"success": True, "message_id": message_id, "error": None}

        except aiosmtplib.SMTPAuthenticationError as exc:
            logger.error("SMTP auth failed for %s: %s", account.email, exc)
            return {"success": False, "message_id": None, "error": f"Authentication failed: {exc}"}
        except aiosmtplib.SMTPConnectError as exc:
            logger.error("SMTP connect failed for %s:%s: %s", smtp_host, smtp_port, exc)
            return {"success": False, "message_id": None, "error": f"Connection failed: {exc}"}
        except aiosmtplib.SMTPResponseException as exc:
            logger.error("SMTP error for %s: %s %s", account.email, exc.code, exc.message)
            return {"success": False, "message_id": None, "error": f"SMTP error {exc.code}: {exc.message}"}
        except Exception as exc:
            logger.exception("Unexpected SMTP error for %s", account.email)
            return {"success": False, "message_id": None, "error": str(exc)}

    async def send_via_mailgun(
        self,
        account: EmailAccount,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict:
        """Send an email via the Mailgun API.

        Args:
            account: The EmailAccount with Mailgun API credentials.
            to_email: Recipient email address.
            subject: Email subject line.
            body_html: HTML body.
            body_text: Plain-text body.
            headers: Optional custom headers (prefixed with h:).

        Returns:
            Dict with success, message_id, and error fields.
        """
        headers = headers or {}
        domain = account.mailgun_domain or account.email.split("@")[1]
        api_key = account.mailgun_api_key

        if not api_key:
            return {"success": False, "message_id": None, "error": "Mailgun API key not configured"}

        from_address = (
            f"{account.from_name} <{account.email}>" if account.from_name else account.email
        )

        data = {
            "from": from_address,
            "to": [to_email],
            "subject": subject,
            "html": body_html,
            "text": body_text,
            "o:tracking": "no",  # We handle tracking ourselves
        }

        # Mailgun custom headers use h: prefix
        for key, value in headers.items():
            data[f"h:{key}"] = value

        url = f"https://api.mailgun.net/v3/{domain}/messages"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    url,
                    auth=("api", api_key),
                    data=data,
                )

            if response.status_code == 200:
                resp_data = response.json()
                message_id = resp_data.get("id", "")
                logger.info("Mailgun email sent from %s to %s [%s]", account.email, to_email, message_id)
                return {"success": True, "message_id": message_id, "error": None}
            else:
                error_msg = response.text
                logger.error("Mailgun API error %d: %s", response.status_code, error_msg)
                return {"success": False, "message_id": None, "error": f"Mailgun error {response.status_code}: {error_msg}"}

        except httpx.TimeoutException:
            return {"success": False, "message_id": None, "error": "Mailgun API request timed out"}
        except Exception as exc:
            logger.exception("Mailgun send failed for %s", account.email)
            return {"success": False, "message_id": None, "error": str(exc)}

    def inject_tracking_pixel(self, html_body: str, tracking_id: str) -> str:
        """Inject a 1x1 transparent tracking pixel before the closing body tag.

        Args:
            html_body: The HTML email body.
            tracking_id: Unique tracking ID for this email send.

        Returns:
            HTML body with tracking pixel injected.
        """
        pixel_url = f"{settings.TRACKING_DOMAIN}/t/{tracking_id}.gif"
        pixel_tag = (
            f'<img src="{pixel_url}" width="1" height="1" '
            f'style="display:none;width:1px;height:1px;border:0;" alt="" />'
        )

        # Try to inject before </body>
        if "</body>" in html_body.lower():
            idx = html_body.lower().rfind("</body>")
            return html_body[:idx] + pixel_tag + html_body[idx:]

        # Fallback: append at the end
        return html_body + pixel_tag

    def wrap_links_for_tracking(self, html_body: str, tracking_id: str) -> str:
        """Replace all links in HTML with tracking redirect URLs.

        Preserves link text, attributes, and any mailto: or anchor links.

        Args:
            html_body: The HTML email body.
            tracking_id: Unique tracking ID for this email send.

        Returns:
            HTML body with all http/https links wrapped for click tracking.
        """
        def _replace_link(match: re.Match) -> str:
            full_match = match.group(0)
            url = match.group(1)

            # Skip mailto links, anchors, and unsubscribe links
            if url.startswith(("mailto:", "#", "tel:")):
                return full_match
            if "unsubscribe" in url.lower():
                return full_match

            encoded_url = base64.urlsafe_b64encode(url.encode()).decode()
            tracking_url = f"{settings.TRACKING_DOMAIN}/c/{tracking_id}?url={encoded_url}"
            return full_match.replace(url, tracking_url)

        # Match href="..." in anchor tags
        pattern = r'<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>'
        return re.sub(pattern, _replace_link, html_body, flags=re.IGNORECASE)

    async def rotate_account(
        self, account_ids: List[str], db: AsyncSession
    ) -> Optional[EmailAccount]:
        """Select the next sending account using round-robin with limit checks.

        Picks the account with the lowest sent_today count that has not exceeded
        its daily limit and has a healthy status.

        Args:
            account_ids: List of EmailAccount UUIDs to choose from.
            db: Async database session.

        Returns:
            The selected EmailAccount, or None if all accounts are exhausted.
        """
        if not account_ids:
            return None

        result = await db.execute(
            select(EmailAccount)
            .where(
                EmailAccount.id.in_(account_ids),
                EmailAccount.health_status != "error",
                EmailAccount.is_active == True,
            )
            .order_by(EmailAccount.sent_today.asc())
        )
        accounts = result.scalars().all()

        for account in accounts:
            daily_limit = account.daily_limit or 50
            if (account.sent_today or 0) < daily_limit:
                return account

        logger.warning("All accounts have reached their daily send limits")
        return None

    async def increment_sent_count(self, account_id: str, db: AsyncSession) -> None:
        """Increment the sent_today counter and update last_sent_at.

        Args:
            account_id: UUID of the email account.
            db: Async database session.
        """
        await db.execute(
            update(EmailAccount)
            .where(EmailAccount.id == account_id)
            .values(
                sent_today=EmailAccount.sent_today + 1,
                last_sent_at=datetime.now(timezone.utc),
            )
        )
        await db.commit()

    async def reset_daily_counts(self, db: AsyncSession) -> None:
        """Reset sent_today counters for all accounts. Run daily at midnight.

        Args:
            db: Async database session.
        """
        await db.execute(
            update(EmailAccount).values(sent_today=0)
        )
        await db.commit()
        logger.info("Reset daily send counts for all email accounts")
