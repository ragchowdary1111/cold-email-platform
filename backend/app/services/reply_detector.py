"""
Reply detection and inbox monitoring service.

Connects to IMAP inboxes, detects replies to campaign emails, categorizes
them by sentiment (interested, not interested, out-of-office, bounce),
and updates campaign contact statuses accordingly.
"""

import asyncio
import email as email_lib
import imaplib
import logging
import re
import uuid
from datetime import datetime, timezone
from email import policy
from email.utils import parseaddr
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.campaign import Campaign, CampaignContact
from app.models.contact import Contact
from app.models.email_account import EmailAccount
from app.models.tracking import TrackingEvent

logger = logging.getLogger(__name__)

# Keyword sets for reply categorization
POSITIVE_KEYWORDS: List[str] = [
    "interested", "tell me more", "sounds good", "schedule", "let's chat",
    "love to", "great", "yes", "absolutely", "when can", "let's talk",
    "sounds interesting", "i'd like", "set up a time", "send me more",
    "can we meet", "calendar", "available", "learn more", "curious",
    "let's connect", "free to chat", "would love", "sign me up",
    "count me in", "i'm in", "looks great", "perfect", "wonderful",
]

NEGATIVE_KEYWORDS: List[str] = [
    "not interested", "remove me", "unsubscribe", "stop", "no thanks",
    "don't contact", "not looking", "wrong person", "opt out", "take me off",
    "please remove", "no longer", "not relevant", "stop emailing",
    "do not contact", "not the right", "leave me alone", "spam",
    "not for us", "pass on this", "decline", "not at this time",
]

OOO_KEYWORDS: List[str] = [
    "out of office", "on vacation", "away from", "returning on",
    "automatic reply", "auto-reply", "autoreply", "maternity leave",
    "currently unavailable", "limited access", "out of the office",
    "on leave", "on holiday", "be back", "return to the office",
    "away until", "i am out", "i'm out", "back on",
]

BOUNCE_KEYWORDS: List[str] = [
    "delivery failed", "undeliverable", "delivery status notification",
    "mail delivery failed", "mailer-daemon", "delivery failure",
    "returned mail", "message not delivered", "mailbox not found",
    "address rejected", "user unknown", "no such user", "mailbox full",
    "over quota", "does not exist", "unknown user",
]

# IMAP server configuration for known providers
IMAP_PROVIDERS: Dict[str, Dict] = {
    "gmail": {"host": "imap.gmail.com", "port": 993},
    "outlook": {"host": "outlook.office365.com", "port": 993},
    "zoho": {"host": "imap.zoho.com", "port": 993},
    "yahoo": {"host": "imap.mail.yahoo.com", "port": 993},
}


class ReplyDetector:
    """Detect and categorize replies to campaign emails via IMAP."""

    async def check_inbox(self, account: EmailAccount, db: AsyncSession) -> List[Dict]:
        """Check an IMAP inbox for new replies to campaign emails.

        Searches for unseen messages, matches them to campaign contacts,
        categorizes the reply, records tracking events, and optionally
        stops the campaign sequence for that contact.

        Args:
            account: The EmailAccount whose inbox to check.
            db: Async database session.

        Returns:
            List of dicts describing each detected reply.
        """
        detected_replies: List[Dict] = []

        try:
            imap = await self.connect_imap(account)
            if not imap:
                return detected_replies

            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: imap.select("INBOX"))

            _, message_ids = await loop.run_in_executor(
                None, lambda: imap.search(None, "UNSEEN")
            )

            if not message_ids or not message_ids[0]:
                await loop.run_in_executor(None, imap.logout)
                return detected_replies

            msg_id_list = message_ids[0].split()
            logger.info("Found %d unseen messages in %s", len(msg_id_list), account.email)

            for msg_id in msg_id_list:
                try:
                    reply_info = await self._process_message(
                        imap, msg_id, account, db, loop
                    )
                    if reply_info:
                        detected_replies.append(reply_info)
                except Exception as exc:
                    logger.error("Error processing message %s: %s", msg_id, exc)
                    continue

            await loop.run_in_executor(None, imap.logout)

        except Exception as exc:
            logger.exception("Error checking inbox for %s: %s", account.email, exc)

        return detected_replies

    async def _process_message(
        self,
        imap,
        msg_id: bytes,
        account: EmailAccount,
        db: AsyncSession,
        loop: asyncio.AbstractEventLoop,
    ) -> Optional[Dict]:
        """Process a single IMAP message.

        Args:
            imap: The IMAP connection.
            msg_id: The IMAP message ID.
            account: The sending account.
            db: Async database session.
            loop: Event loop for executor calls.

        Returns:
            Dict with reply info if it's a campaign reply, else None.
        """
        _, msg_data = await loop.run_in_executor(
            None, lambda: imap.fetch(msg_id, "(RFC822)")
        )

        if not msg_data or not msg_data[0] or not isinstance(msg_data[0], tuple):
            return None

        raw_email = msg_data[0][1]
        parsed = email_lib.message_from_bytes(raw_email, policy=policy.default)

        # Extract headers
        from_header = parsed.get("From", "")
        _, from_email = parseaddr(from_header)
        from_email = from_email.lower().strip()

        subject = parsed.get("Subject", "")
        in_reply_to = parsed.get("In-Reply-To", "")
        references = parsed.get("References", "")

        # Skip warmup emails
        if parsed.get("X-Warmup-ID"):
            return None

        # Extract body text
        body = self._extract_body(parsed)

        # Try to match to a campaign contact by sender email
        campaign_contact = await self._match_campaign_contact(from_email, account, db)
        if not campaign_contact:
            # Not a campaign reply
            return None

        # Categorize the reply
        category = self.categorize_reply(subject, body)
        sentiment = self.analyze_sentiment(body)

        # Record tracking event
        event = TrackingEvent(
            id=uuid.uuid4(),
            campaign_contact_id=campaign_contact.id,
            event_type="replied",
            reply_category=category,
            reply_snippet=body[:500] if body else None,
            created_at=datetime.now(timezone.utc),
        )
        db.add(event)

        # Update campaign contact status
        campaign_contact.replied_at = datetime.now(timezone.utc)
        campaign_contact.status = "replied"
        campaign_contact.reply_category = category

        # Stop campaign for this contact if configured
        campaign_result = await db.execute(
            select(Campaign).where(Campaign.id == campaign_contact.campaign_id)
        )
        campaign = campaign_result.scalar_one_or_none()
        if campaign and getattr(campaign, "stop_on_reply", True):
            campaign_contact.is_active = False

        await db.commit()

        logger.info(
            "Reply detected from %s (category=%s, campaign_contact=%s)",
            from_email, category, campaign_contact.id,
        )

        return {
            "from_email": from_email,
            "subject": subject,
            "category": category,
            "sentiment": sentiment,
            "campaign_contact_id": str(campaign_contact.id),
            "body_preview": body[:200] if body else "",
        }

    async def _match_campaign_contact(
        self,
        from_email: str,
        account: EmailAccount,
        db: AsyncSession,
    ) -> Optional[CampaignContact]:
        """Match a reply sender to a campaign contact.

        Args:
            from_email: The email address that sent the reply.
            account: The sending account that received the reply.
            db: Async database session.

        Returns:
            The matching CampaignContact or None.
        """
        result = await db.execute(
            select(CampaignContact)
            .join(Contact, Contact.id == CampaignContact.contact_id)
            .where(
                Contact.email == from_email,
                CampaignContact.status.in_(["sent", "opened", "clicked"]),
            )
            .order_by(CampaignContact.created_at.desc())
        )
        return result.scalar_one_or_none()

    def _extract_body(self, msg) -> str:
        """Extract the text body from a parsed email message.

        Prefers plain text; falls back to HTML with tag stripping.

        Args:
            msg: Parsed email.message.EmailMessage object.

        Returns:
            Extracted body text string.
        """
        body = ""

        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                disposition = str(part.get("Content-Disposition", ""))

                if "attachment" in disposition:
                    continue

                if content_type == "text/plain":
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        try:
                            body = payload.decode(charset, errors="replace")
                        except Exception:
                            body = payload.decode("utf-8", errors="replace")
                        break
                elif content_type == "text/html" and not body:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        try:
                            html = payload.decode(charset, errors="replace")
                        except Exception:
                            html = payload.decode("utf-8", errors="replace")
                        body = self._strip_html(html)
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                try:
                    body = payload.decode(charset, errors="replace")
                except Exception:
                    body = payload.decode("utf-8", errors="replace")

                if msg.get_content_type() == "text/html":
                    body = self._strip_html(body)

        return body.strip()

    def _strip_html(self, html: str) -> str:
        """Strip HTML tags and decode entities for plain text extraction."""
        # Remove style and script blocks
        text = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
        # Replace br/p tags with newlines
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
        text = re.sub(r"</p>", "\n", text, flags=re.IGNORECASE)
        # Strip remaining tags
        text = re.sub(r"<[^>]+>", "", text)
        # Decode common HTML entities
        text = text.replace("&nbsp;", " ").replace("&amp;", "&")
        text = text.replace("&lt;", "<").replace("&gt;", ">")
        text = text.replace("&quot;", '"').replace("&#39;", "'")
        # Collapse whitespace
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    async def connect_imap(self, account: EmailAccount):
        """Connect to the IMAP server for the given account.

        Args:
            account: The EmailAccount with IMAP credentials.

        Returns:
            An IMAP4_SSL connection or None on failure.
        """
        imap_host = account.imap_host
        imap_port = account.imap_port or 993

        if not imap_host:
            provider = (account.provider or "").lower()
            config = IMAP_PROVIDERS.get(provider, {})
            imap_host = config.get("host", "")
            imap_port = config.get("port", 993)

        if not imap_host:
            logger.warning("No IMAP host configured for %s", account.email)
            return None

        try:
            loop = asyncio.get_event_loop()
            imap = await loop.run_in_executor(
                None, lambda: imaplib.IMAP4_SSL(imap_host, imap_port)
            )
            await loop.run_in_executor(
                None,
                lambda: imap.login(
                    account.imap_username or account.email,
                    account.imap_password or account.smtp_password,
                ),
            )
            return imap
        except imaplib.IMAP4.error as exc:
            logger.error("IMAP auth failed for %s: %s", account.email, exc)
            return None
        except Exception as exc:
            logger.error("IMAP connection failed for %s: %s", account.email, exc)
            return None

    def categorize_reply(self, subject: str, body: str) -> str:
        """Categorize a reply by analyzing subject and body text.

        Categories: interested, not_interested, out_of_office, bounce, neutral.

        Args:
            subject: The reply subject line.
            body: The reply body text.

        Returns:
            Category string.
        """
        combined = f"{subject} {body}".lower()

        # Check for bounce patterns first (usually automated)
        for keyword in BOUNCE_KEYWORDS:
            if keyword in combined:
                return "bounce"

        # Check for OOO patterns (usually auto-generated)
        for keyword in OOO_KEYWORDS:
            if keyword in combined:
                return "out_of_office"

        # Score positive vs negative
        positive_score = sum(1 for kw in POSITIVE_KEYWORDS if kw in combined)
        negative_score = sum(1 for kw in NEGATIVE_KEYWORDS if kw in combined)

        if negative_score > 0 and negative_score >= positive_score:
            return "not_interested"
        if positive_score > 0 and positive_score > negative_score:
            return "interested"

        return "neutral"

    def analyze_sentiment(self, text: str) -> Dict:
        """Analyze the sentiment of reply text using keyword matching.

        Args:
            text: The reply body text.

        Returns:
            Dict with category, confidence (0-1), and keywords_found list.
        """
        if not text:
            return {"category": "neutral", "confidence": 0.0, "keywords_found": []}

        text_lower = text.lower()

        positive_found = [kw for kw in POSITIVE_KEYWORDS if kw in text_lower]
        negative_found = [kw for kw in NEGATIVE_KEYWORDS if kw in text_lower]
        ooo_found = [kw for kw in OOO_KEYWORDS if kw in text_lower]
        bounce_found = [kw for kw in BOUNCE_KEYWORDS if kw in text_lower]

        all_found = positive_found + negative_found + ooo_found + bounce_found

        if bounce_found:
            category = "bounce"
            confidence = min(len(bounce_found) * 0.4, 1.0)
        elif ooo_found:
            category = "out_of_office"
            confidence = min(len(ooo_found) * 0.4, 1.0)
        elif negative_found and len(negative_found) >= len(positive_found):
            category = "not_interested"
            confidence = min(len(negative_found) * 0.3, 1.0)
        elif positive_found and len(positive_found) > len(negative_found):
            category = "interested"
            confidence = min(len(positive_found) * 0.3, 1.0)
        else:
            category = "neutral"
            confidence = 0.3

        return {
            "category": category,
            "confidence": round(confidence, 2),
            "keywords_found": all_found,
        }

    async def get_thread(
        self, campaign_contact_id: str, db: AsyncSession
    ) -> List[Dict]:
        """Get the full email thread for a campaign contact conversation.

        Args:
            campaign_contact_id: The CampaignContact UUID.
            db: Async database session.

        Returns:
            List of event dicts ordered chronologically.
        """
        result = await db.execute(
            select(TrackingEvent)
            .where(
                TrackingEvent.campaign_contact_id == campaign_contact_id,
                TrackingEvent.event_type.in_(["sent", "replied"]),
            )
            .order_by(TrackingEvent.created_at.asc())
        )
        events = result.scalars().all()

        thread = []
        for event in events:
            thread.append({
                "id": str(event.id),
                "event_type": event.event_type,
                "created_at": event.created_at.isoformat() if event.created_at else None,
                "reply_category": getattr(event, "reply_category", None),
                "reply_snippet": getattr(event, "reply_snippet", None),
            })

        return thread
