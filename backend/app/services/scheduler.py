"""
Background job scheduler for the cold email platform.

Uses APScheduler to run periodic tasks: campaign processing, warmup,
reply detection, daily counter resets, and account health checks.
"""

import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from app.config import settings
from app.database import async_session
from app.models.email_account import EmailAccount
from app.models.warmup import WarmupConfig
from app.services.campaign_engine import CampaignEngine
from app.services.email_sender import EmailSenderService
from app.services.reply_detector import ReplyDetector
from app.services.warmup_engine import WarmupEngine

logger = logging.getLogger(__name__)

# Module-level scheduler instance
scheduler = AsyncIOScheduler()


async def start_scheduler() -> None:
    """Initialize and start the background job scheduler.

    Registers all periodic jobs and starts the scheduler loop.
    Should be called once at application startup.
    """
    # 1. Process active campaigns every 5 minutes
    scheduler.add_job(
        process_campaigns_job,
        trigger=IntervalTrigger(minutes=5),
        id="process_campaigns",
        name="Process active campaigns",
        replace_existing=True,
        max_instances=1,
    )

    # 2. Process warmup sends every 30 minutes
    scheduler.add_job(
        process_warmup_job,
        trigger=IntervalTrigger(minutes=30),
        id="process_warmup",
        name="Process warmup emails",
        replace_existing=True,
        max_instances=1,
    )

    # 3. Check IMAP inboxes for replies every 10 minutes
    scheduler.add_job(
        check_replies_job,
        trigger=IntervalTrigger(minutes=10),
        id="check_replies",
        name="Check inboxes for replies",
        replace_existing=True,
        max_instances=1,
    )

    # 4. Reset daily send counts at midnight UTC
    scheduler.add_job(
        reset_daily_counts_job,
        trigger=CronTrigger(hour=0, minute=0),
        id="reset_daily_counts",
        name="Reset daily send counts",
        replace_existing=True,
        max_instances=1,
    )

    # 5. Check account health every hour
    scheduler.add_job(
        check_account_health_job,
        trigger=IntervalTrigger(hours=1),
        id="check_account_health",
        name="Check email account health",
        replace_existing=True,
        max_instances=1,
    )

    # 6. Process warmup replies every 15 minutes
    scheduler.add_job(
        process_warmup_replies_job,
        trigger=IntervalTrigger(minutes=15),
        id="process_warmup_replies",
        name="Process warmup auto-replies",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.start()
    logger.info("Background scheduler started with %d jobs", len(scheduler.get_jobs()))


async def stop_scheduler() -> None:
    """Gracefully shut down the scheduler."""
    if scheduler.running:
        scheduler.shutdown(wait=True)
        logger.info("Background scheduler stopped")


async def process_campaigns_job() -> None:
    """Job: process all active campaigns.

    Creates a fresh database session, runs the campaign engine, and
    handles any top-level errors.
    """
    logger.info("Starting campaign processing job")
    try:
        async with async_session() as db:
            engine = CampaignEngine()
            await engine.process_campaigns(db)
        logger.info("Campaign processing job completed")
    except Exception as exc:
        logger.exception("Campaign processing job failed: %s", exc)


async def process_warmup_job() -> None:
    """Job: process warmup sends for all enabled accounts.

    Iterates through all active warmup configurations and runs the
    warmup engine for each.
    """
    logger.info("Starting warmup processing job")
    try:
        async with async_session() as db:
            warmup = WarmupEngine()

            result = await db.execute(
                select(WarmupConfig).where(WarmupConfig.is_enabled == True)
            )
            configs = result.scalars().all()

            for config in configs:
                try:
                    await warmup.process_warmup(config, db)
                except Exception as exc:
                    logger.error("Warmup failed for config %s: %s", config.id, exc)

        logger.info("Warmup processing job completed (%d configs)", len(configs))
    except Exception as exc:
        logger.exception("Warmup processing job failed: %s", exc)


async def process_warmup_replies_job() -> None:
    """Job: check for warmup emails and auto-reply to them."""
    logger.info("Starting warmup replies processing job")
    try:
        async with async_session() as db:
            warmup = WarmupEngine()

            result = await db.execute(
                select(WarmupConfig).where(
                    WarmupConfig.is_enabled == True,
                    WarmupConfig.reply_enabled == True,
                )
            )
            configs = result.scalars().all()

            for config in configs:
                try:
                    await warmup.process_warmup_replies(config, db)
                except Exception as exc:
                    logger.error("Warmup reply failed for config %s: %s", config.id, exc)

        logger.info("Warmup replies processing job completed")
    except Exception as exc:
        logger.exception("Warmup replies job failed: %s", exc)


async def check_replies_job() -> None:
    """Job: check IMAP inboxes for campaign replies.

    Connects to each active email account's IMAP server and processes
    any new replies.
    """
    logger.info("Starting reply detection job")
    try:
        async with async_session() as db:
            detector = ReplyDetector()

            result = await db.execute(
                select(EmailAccount).where(
                    EmailAccount.is_active == True,
                    EmailAccount.health_status != "error",
                )
            )
            accounts = result.scalars().all()

            total_replies = 0
            for account in accounts:
                try:
                    replies = await detector.check_inbox(account, db)
                    total_replies += len(replies)
                except Exception as exc:
                    logger.error("Reply check failed for %s: %s", account.email, exc)

        logger.info("Reply detection job completed (%d replies found)", total_replies)
    except Exception as exc:
        logger.exception("Reply detection job failed: %s", exc)


async def reset_daily_counts_job() -> None:
    """Job: reset sent_today counters for all email accounts.

    Runs daily at midnight UTC.
    """
    logger.info("Resetting daily send counts")
    try:
        async with async_session() as db:
            sender = EmailSenderService()
            await sender.reset_daily_counts(db)
        logger.info("Daily send counts reset complete")
    except Exception as exc:
        logger.exception("Daily count reset failed: %s", exc)


async def check_account_health_job() -> None:
    """Job: verify SMTP/IMAP connectivity for all active email accounts.

    Tests SMTP connection for each account and updates the health_status
    field accordingly.
    """
    logger.info("Starting account health check job")
    try:
        async with async_session() as db:
            import aiosmtplib

            result = await db.execute(
                select(EmailAccount).where(EmailAccount.is_active == True)
            )
            accounts = result.scalars().all()

            for account in accounts:
                health = "healthy"
                error_msg = None

                try:
                    # Test SMTP connectivity
                    smtp_host = account.smtp_host
                    smtp_port = account.smtp_port or 587

                    if not smtp_host:
                        from app.services.email_sender import SMTP_PROVIDERS
                        provider = (account.provider or "custom").lower()
                        provider_config = SMTP_PROVIDERS.get(provider, {})
                        smtp_host = provider_config.get("host", "")
                        smtp_port = provider_config.get("port", 587)

                    if smtp_host:
                        use_tls = smtp_port == 465
                        smtp = aiosmtplib.SMTP(
                            hostname=smtp_host,
                            port=smtp_port,
                            use_tls=use_tls,
                            timeout=15,
                        )
                        await smtp.connect()
                        if not use_tls:
                            try:
                                await smtp.starttls()
                            except Exception:
                                pass
                        await smtp.login(
                            account.smtp_username or account.email,
                            account.smtp_password,
                        )
                        await smtp.quit()
                    else:
                        health = "warning"
                        error_msg = "No SMTP host configured"

                except aiosmtplib.SMTPAuthenticationError as exc:
                    health = "error"
                    error_msg = f"Authentication failed: {str(exc)[:200]}"
                except aiosmtplib.SMTPConnectError as exc:
                    health = "error"
                    error_msg = f"Connection failed: {str(exc)[:200]}"
                except Exception as exc:
                    health = "warning"
                    error_msg = f"Health check error: {str(exc)[:200]}"

                # Update account health status
                account.health_status = health
                account.health_checked_at = datetime.now(timezone.utc)
                if error_msg:
                    account.health_error = error_msg

                logger.debug(
                    "Account %s health: %s%s",
                    account.email, health,
                    f" ({error_msg})" if error_msg else "",
                )

            await db.commit()

        logger.info("Account health check job completed (%d accounts)", len(accounts))
    except Exception as exc:
        logger.exception("Account health check job failed: %s", exc)
