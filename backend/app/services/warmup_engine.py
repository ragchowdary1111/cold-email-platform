"""
Email account warmup engine.

Gradually increases sending volume to build sender reputation with ISPs.
Manages warmup email exchanges between accounts in the warmup pool,
auto-replies, and reputation scoring.
"""

import asyncio
import email as email_lib
import imaplib
import logging
import random
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.email_account import EmailAccount
from app.models.warmup import WarmupConfig, WarmupEmail
from app.services.email_sender import EmailSenderService

logger = logging.getLogger(__name__)

# Realistic warmup email subjects
WARMUP_SUBJECTS: List[str] = [
    "Quick question about your experience",
    "Following up on our conversation",
    "Thought you might find this interesting",
    "Have you seen this yet?",
    "Wanted to get your thoughts",
    "A quick update from my end",
    "Something came up that I wanted to share",
    "I was thinking about what you said",
    "Checking in on a few things",
    "Do you have a moment?",
    "A brief question for you",
    "Interesting article I came across",
    "Wanted to loop you in on this",
    "Just circling back on this",
    "Quick heads up about something",
    "Your input would be appreciated",
    "Touching base about last week",
    "A thought I had earlier today",
    "Can I get your opinion on something?",
    "Hope your week is going well",
    "Sharing something I found helpful",
    "Regarding our earlier discussion",
    "A few things I wanted to mention",
    "Looking forward to catching up",
]

# Realistic warmup email bodies
WARMUP_BODIES: List[str] = [
    "Hey, I was thinking about what you mentioned the other day and wanted to follow up. Do you have any more details on that?",
    "Just wanted to circle back on this. I've been looking into it more and think there might be some good opportunities here.",
    "I came across something interesting today that reminded me of our chat. Would love to hear your perspective on it.",
    "Hope things are going well on your end. I had a quick question about the project we discussed -- do you have a few minutes this week?",
    "I wanted to share this with you because I think it could be really relevant to what you're working on. Let me know what you think!",
    "It's been a while since we caught up. How have things been? I've got some updates I'd love to share with you.",
    "I was reviewing some notes from our last conversation and wanted to clarify a couple of points. When would be a good time to chat?",
    "Just a quick note to say thanks for your help last week. It really made a difference and I appreciate you taking the time.",
    "I've been thinking about the approach we discussed and I think I have a few ideas that could work. Would you be open to hearing them?",
    "Something came up that I thought you should know about. Nothing urgent, but definitely worth being aware of.",
    "I noticed an article about the topic we were discussing. It had some interesting data points that I think you'd find useful.",
    "Quick question -- did you end up moving forward with that plan we talked about? Curious to hear how it turned out.",
    "I hope your week is off to a great start. Wanted to quickly touch base about a couple of things before the end of the week.",
    "Remember that idea we bounced around? I tried it out and the results were actually pretty promising. Happy to share more details.",
    "I know you mentioned you were busy, so no rush on this at all, but when you get a chance I'd love your thoughts on something.",
    "Just dropping a quick note to check in. How has everything been going? Let me know if there's anything I can help with.",
    "I found a great resource related to what we were discussing. I'll forward it along -- I think you'll find it really valuable.",
    "It was great talking to you recently. Your insights on the topic were really helpful. Looking forward to our next conversation.",
    "I have a small favor to ask when you have a moment. Nothing big, just need a quick opinion on something I've been working on.",
    "Wanted to let you know that I followed your advice and it worked out really well. Thanks for the recommendation!",
]

# Realistic warmup reply bodies
WARMUP_REPLIES: List[str] = [
    "Thanks for reaching out! That's a great point. I'll look into it and get back to you soon.",
    "I appreciate you sharing this. Let me think about it and I'll follow up with my thoughts.",
    "Great to hear from you! Yes, I think that makes a lot of sense. Let's discuss further when you're free.",
    "Thanks for the heads up. I wasn't aware of that, so this is really helpful information.",
    "That's interesting! I had a similar experience recently. Would be happy to compare notes sometime.",
    "Good timing -- I was actually just thinking about this. Let me pull some info together and get back to you.",
    "I really appreciate you looping me in. I'll review everything and let you know my thoughts by end of week.",
    "Sounds good! I'm on board with that approach. Let me know what the next steps are.",
    "Thanks for the update. Everything looks good from my end. Keep me posted on how things develop.",
    "That's a great idea. I've been wanting to explore something along those lines. Count me in!",
    "I'm glad you brought this up. I think we're on the same page. Let's set up some time to go over the details.",
    "Thanks for following up on this. I agree with your assessment. Let's move forward with the plan.",
    "This is really helpful, thank you! I'll take a closer look and share my feedback soon.",
    "Great point. I hadn't considered that angle before. It definitely changes how I'm thinking about this.",
    "Appreciate you keeping me in the loop. Everything is tracking well. No concerns from my side.",
    "You're absolutely right about that. Let me know if you need any help with the next phase.",
    "That's exactly what I was hoping to hear. Thanks for taking the time to look into it!",
    "Really glad you reached out about this. I've been meaning to discuss it. How about a call this week?",
    "Thanks for the kind words! Happy to help anytime. Don't hesitate to reach out again.",
    "This resonates with me. I've had similar thoughts. Would love to brainstorm together soon.",
]


class WarmupEngine:
    """Manages email account warmup to build sender reputation."""

    def __init__(self):
        self._sender = EmailSenderService()

    async def process_warmup(self, config: WarmupConfig, db: AsyncSession) -> None:
        """Run daily warmup for an account.

        Calculates today's target volume, sends warmup emails to other accounts
        in the pool, and updates progress.

        Args:
            config: The warmup configuration for the account.
            db: Async database session.
        """
        if not config.is_enabled:
            return

        # Load the email account
        result = await db.execute(
            select(EmailAccount).where(EmailAccount.id == config.email_account_id)
        )
        account = result.scalar_one_or_none()
        if not account or not account.is_active:
            logger.warning("Warmup account %s not found or inactive", config.email_account_id)
            return

        # Calculate today's volume
        target_volume = self.calculate_daily_volume(config)
        if target_volume <= 0:
            return

        # Get pool of recipient emails
        pool_emails = await self.get_warmup_pool_emails(str(config.email_account_id), db)
        if not pool_emails:
            logger.warning("No warmup pool emails available for account %s", account.email)
            return

        # Count how many warmup emails we've already sent today
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        sent_today_result = await db.execute(
            select(func.count(WarmupEmail.id)).where(
                WarmupEmail.from_account_id == config.email_account_id,
                WarmupEmail.sent_at >= today_start,
            )
        )
        sent_today = sent_today_result.scalar() or 0

        remaining = target_volume - sent_today
        if remaining <= 0:
            logger.info("Warmup volume already reached for %s (%d/%d)", account.email, sent_today, target_volume)
            return

        # Send warmup emails
        sent_count = 0
        for _ in range(remaining):
            to_email = random.choice(pool_emails)
            try:
                await self.send_warmup_email(account, to_email, config, db)
                sent_count += 1
                # Random delay between sends (30-120 seconds)
                delay = random.uniform(30, 120)
                await asyncio.sleep(delay)
            except Exception as exc:
                logger.error("Warmup send failed from %s: %s", account.email, exc)
                break

        # Update days_completed
        if sent_count > 0:
            await db.execute(
                update(WarmupConfig)
                .where(WarmupConfig.id == config.id)
                .values(
                    days_completed=(config.days_completed or 0) + 1,
                    updated_at=datetime.now(timezone.utc),
                )
            )
            await db.commit()
            logger.info(
                "Warmup complete for %s: sent %d/%d emails (day %d)",
                account.email, sent_count, target_volume, (config.days_completed or 0) + 1,
            )

    async def send_warmup_email(
        self,
        from_account: EmailAccount,
        to_email: str,
        config: WarmupConfig,
        db: AsyncSession,
    ) -> None:
        """Send a single warmup email with realistic content.

        Args:
            from_account: The sending EmailAccount.
            to_email: Recipient email address (another warmup pool account).
            config: The warmup configuration.
            db: Async database session.
        """
        subject = random.choice(WARMUP_SUBJECTS)
        body_text = random.choice(WARMUP_BODIES)
        body_html = f"<html><body><p>{body_text}</p></body></html>"

        # Add a warmup identifier header so replies can be detected
        warmup_id = str(uuid.uuid4())
        custom_headers = {"X-Warmup-ID": warmup_id}

        result = await self._sender.send_via_smtp(
            from_account, to_email, subject, body_html, body_text, headers=custom_headers
        )

        # Record the warmup email
        warmup_email = WarmupEmail(
            id=uuid.uuid4(),
            warmup_config_id=config.id,
            from_account_id=from_account.id,
            to_email=to_email,
            subject=subject,
            message_id=result.get("message_id"),
            warmup_id=warmup_id,
            sent_at=datetime.now(timezone.utc),
            is_replied=False,
        )
        db.add(warmup_email)
        await db.commit()

        if not result["success"]:
            logger.warning("Warmup email failed from %s to %s: %s", from_account.email, to_email, result["error"])

    async def process_warmup_replies(self, config: WarmupConfig, db: AsyncSession) -> None:
        """Check IMAP inbox for warmup emails and auto-reply to them.

        Args:
            config: The warmup configuration for the account.
            db: Async database session.
        """
        if not config.is_enabled or not config.reply_enabled:
            return

        result = await db.execute(
            select(EmailAccount).where(EmailAccount.id == config.email_account_id)
        )
        account = result.scalar_one_or_none()
        if not account:
            return

        try:
            imap = await self._connect_imap(account)
            if not imap:
                return

            # Search for unseen messages with warmup header
            imap.select("INBOX")
            _, message_ids = imap.search(None, "UNSEEN")

            if not message_ids or not message_ids[0]:
                imap.logout()
                return

            msg_id_list = message_ids[0].split()

            for msg_id in msg_id_list:
                try:
                    _, msg_data = imap.fetch(msg_id, "(RFC822)")
                    if not msg_data or not msg_data[0]:
                        continue

                    raw_email = msg_data[0][1]
                    parsed = email_lib.message_from_bytes(raw_email)

                    warmup_id = parsed.get("X-Warmup-ID", "")
                    if not warmup_id:
                        continue

                    # This is a warmup email -- check if already replied
                    warmup_result = await db.execute(
                        select(WarmupEmail).where(
                            WarmupEmail.warmup_id == warmup_id,
                            WarmupEmail.is_replied == False,
                        )
                    )
                    warmup_email = warmup_result.scalar_one_or_none()
                    if not warmup_email:
                        continue

                    # Move to inbox (ensure not in spam)
                    imap.store(msg_id, "+FLAGS", "\\Seen")

                    # Auto-reply
                    from_addr = parsed.get("From", "")
                    reply_subject = f"Re: {parsed.get('Subject', '')}"
                    reply_body = random.choice(WARMUP_REPLIES)
                    reply_html = f"<html><body><p>{reply_body}</p></body></html>"

                    # Extract the actual email from the "From" header
                    from_email = from_addr
                    if "<" in from_addr and ">" in from_addr:
                        from_email = from_addr.split("<")[1].split(">")[0]

                    reply_headers = {
                        "In-Reply-To": parsed.get("Message-ID", ""),
                        "References": parsed.get("Message-ID", ""),
                        "X-Warmup-ID": warmup_id,
                    }

                    await self._sender.send_via_smtp(
                        account, from_email, reply_subject, reply_html, reply_body,
                        headers=reply_headers,
                    )

                    # Mark as replied
                    await db.execute(
                        update(WarmupEmail)
                        .where(WarmupEmail.id == warmup_email.id)
                        .values(
                            is_replied=True,
                            replied_at=datetime.now(timezone.utc),
                        )
                    )
                    await db.commit()

                    logger.info("Warmup auto-reply sent from %s to %s", account.email, from_email)

                except Exception as exc:
                    logger.error("Error processing warmup message %s: %s", msg_id, exc)
                    continue

            imap.logout()

        except Exception as exc:
            logger.exception("Error checking warmup inbox for %s: %s", account.email, exc)

    async def _connect_imap(self, account: EmailAccount):
        """Connect to the IMAP server for the given account.

        Args:
            account: The EmailAccount with IMAP credentials.

        Returns:
            An IMAP connection or None on failure.
        """
        imap_host = account.imap_host
        imap_port = account.imap_port or 993

        if not imap_host:
            provider = (account.provider or "").lower()
            imap_hosts = {
                "gmail": "imap.gmail.com",
                "outlook": "outlook.office365.com",
                "zoho": "imap.zoho.com",
                "yahoo": "imap.mail.yahoo.com",
            }
            imap_host = imap_hosts.get(provider, "")

        if not imap_host:
            logger.warning("No IMAP host configured for %s", account.email)
            return None

        try:
            loop = asyncio.get_event_loop()
            imap = await loop.run_in_executor(
                None,
                lambda: imaplib.IMAP4_SSL(imap_host, imap_port),
            )
            await loop.run_in_executor(
                None,
                lambda: imap.login(
                    account.imap_username or account.email,
                    account.imap_password or account.smtp_password,
                ),
            )
            return imap
        except Exception as exc:
            logger.error("IMAP connection failed for %s: %s", account.email, exc)
            return None

    async def calculate_reputation(self, config: WarmupConfig, db: AsyncSession) -> float:
        """Calculate the account reputation score from 0 to 100.

        Score is based on:
        - Days warmed up (30% weight, max 30 days)
        - Reply rate (30% weight)
        - Volume reached vs max (20% weight)
        - Bounce rate penalty (20% weight)

        Args:
            config: The warmup configuration.
            db: Async database session.

        Returns:
            Reputation score between 0.0 and 100.0.
        """
        score = 0.0

        # Days warmup component (max 30 points at 30 days)
        days = config.days_completed or 0
        score += min(days / 30.0, 1.0) * 30.0

        # Get warmup email stats
        total_result = await db.execute(
            select(func.count(WarmupEmail.id)).where(
                WarmupEmail.warmup_config_id == config.id,
            )
        )
        total_sent = total_result.scalar() or 0

        replied_result = await db.execute(
            select(func.count(WarmupEmail.id)).where(
                WarmupEmail.warmup_config_id == config.id,
                WarmupEmail.is_replied == True,
            )
        )
        total_replied = replied_result.scalar() or 0

        # Reply rate component (max 30 points)
        if total_sent > 0:
            reply_rate = total_replied / total_sent
            score += min(reply_rate * 2.0, 1.0) * 30.0  # 50%+ reply rate = full marks

        # Volume component (max 20 points)
        current_volume = self.calculate_daily_volume(config)
        max_volume = config.max_volume or 40
        if max_volume > 0:
            volume_ratio = current_volume / max_volume
            score += min(volume_ratio, 1.0) * 20.0

        # Bounce penalty (deduct up to 20 points)
        # For now, assume no bounces tracked in warmup emails -- full 20 points
        score += 20.0

        return round(min(score, 100.0), 1)

    async def get_warmup_pool_emails(
        self, exclude_account_id: str, db: AsyncSession
    ) -> List[str]:
        """Get email addresses of other warmup-enabled accounts.

        Args:
            exclude_account_id: Account ID to exclude (the sender).
            db: Async database session.

        Returns:
            List of email addresses in the warmup pool.
        """
        result = await db.execute(
            select(EmailAccount.email)
            .join(WarmupConfig, WarmupConfig.email_account_id == EmailAccount.id)
            .where(
                WarmupConfig.is_enabled == True,
                EmailAccount.id != exclude_account_id,
                EmailAccount.is_active == True,
            )
        )
        return [row[0] for row in result.all()]

    def calculate_daily_volume(self, config: WarmupConfig) -> int:
        """Calculate how many warmup emails to send today.

        Uses linear ramp-up from start_volume to max_volume based on
        daily_increase and days_completed.

        Args:
            config: The warmup configuration.

        Returns:
            Number of emails to send today.
        """
        start = config.start_volume or 2
        increase = config.daily_increase or 2
        max_vol = config.max_volume or 40
        days = config.days_completed or 0

        volume = start + (increase * days)
        return min(volume, max_vol)
