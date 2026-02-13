"""
Campaign orchestration engine.

Manages the execution of email campaigns: scheduling sends, processing
multi-step sequences, evaluating conditions, personalizing content,
handling A/B testing, and coordinating account rotation.
"""

import logging
import random
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

from zoneinfo import ZoneInfo
from sqlalchemy import select, update, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.campaign import Campaign, CampaignStep, CampaignContact
from app.models.contact import Contact
from app.models.email_account import EmailAccount
from app.services.email_sender import EmailSenderService
from app.services.tracking import TrackingService
from app.services.webhook_service import WebhookService
from app.utils.template_engine import TemplateEngine
from app.utils.spintax import process_spintax

logger = logging.getLogger(__name__)


class CampaignEngine:
    """Orchestrates campaign execution -- sends emails, manages sequences."""

    def __init__(self):
        self._sender = EmailSenderService()
        self._tracker = TrackingService()
        self._webhooks = WebhookService()
        self._template = TemplateEngine()

    async def process_campaigns(self, db: AsyncSession) -> None:
        """Main entry point: process all active campaigns.

        Iterates every active campaign, checks the schedule window, and
        processes pending contacts.

        Args:
            db: Async database session.
        """
        result = await db.execute(
            select(Campaign).where(
                Campaign.status == "active",
                Campaign.is_active == True,
            )
        )
        campaigns = result.scalars().all()

        for campaign in campaigns:
            try:
                if not await self.check_schedule_window(campaign):
                    logger.debug("Campaign %s outside schedule window", campaign.id)
                    continue

                await self._process_single_campaign(campaign, db)
            except Exception as exc:
                logger.exception("Error processing campaign %s: %s", campaign.id, exc)

    async def _process_single_campaign(
        self, campaign: Campaign, db: AsyncSession
    ) -> None:
        """Process all pending contacts for a single campaign.

        Args:
            campaign: The active Campaign to process.
            db: Async database session.
        """
        # Get contacts ready to be processed
        now = datetime.now(timezone.utc)
        result = await db.execute(
            select(CampaignContact).where(
                CampaignContact.campaign_id == campaign.id,
                CampaignContact.is_active == True,
                CampaignContact.status.in_(["pending", "sent", "opened", "clicked"]),
                # Only contacts whose next step is due
                (
                    (CampaignContact.next_step_scheduled_at.is_(None))
                    | (CampaignContact.next_step_scheduled_at <= now)
                ),
            )
        )
        pending_contacts = result.scalars().all()

        if not pending_contacts:
            # Check if all contacts are done
            all_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == campaign.id,
                    CampaignContact.is_active == True,
                    CampaignContact.status.in_(["pending", "sent", "opened", "clicked"]),
                )
            )
            remaining = all_result.scalar() or 0
            if remaining == 0:
                await self.complete_campaign(campaign, db)
            return

        for contact_record in pending_contacts:
            try:
                await self.process_campaign_contact(campaign, contact_record, db)
            except Exception as exc:
                logger.error(
                    "Error processing contact %s in campaign %s: %s",
                    contact_record.id, campaign.id, exc,
                )

    async def process_campaign_contact(
        self,
        campaign: Campaign,
        campaign_contact: CampaignContact,
        db: AsyncSession,
    ) -> None:
        """Process a single contact's next step in a campaign.

        Determines the current step, evaluates conditions, sends the email
        if conditions are met, and schedules the next step.

        Args:
            campaign: The parent Campaign.
            campaign_contact: The CampaignContact record.
            db: Async database session.
        """
        current_step_number = campaign_contact.current_step or 1

        # Get the current step (handle A/B testing)
        step = await self.handle_ab_testing(campaign, current_step_number, db)
        if not step:
            # No more steps -- mark contact as completed
            campaign_contact.status = "completed"
            campaign_contact.is_active = False
            await db.commit()
            return

        # Check conditions if step has them
        condition_type = getattr(step, "condition_type", None)
        if condition_type:
            if not self.evaluate_condition(condition_type, campaign_contact):
                # Condition not met -- schedule a re-check or skip
                await self.schedule_next_step(campaign, campaign_contact, step, db)
                return

        # Load the contact data for personalization
        contact_result = await db.execute(
            select(Contact).where(Contact.id == campaign_contact.contact_id)
        )
        contact = contact_result.scalar_one_or_none()
        if not contact:
            logger.warning("Contact %s not found", campaign_contact.contact_id)
            campaign_contact.is_active = False
            await db.commit()
            return

        # Send the email
        await self.send_campaign_email(
            campaign, step, contact, campaign_contact, db
        )

        # Schedule the next step
        await self.schedule_next_step(campaign, campaign_contact, step, db)

    def evaluate_condition(
        self, condition_type: str, campaign_contact: CampaignContact
    ) -> bool:
        """Evaluate whether a step condition is met for a contact.

        Args:
            condition_type: One of: opened, not_opened, clicked, not_clicked,
                            replied, not_replied.
            campaign_contact: The CampaignContact with tracking data.

        Returns:
            True if the condition is satisfied.
        """
        conditions = {
            "opened": lambda cc: cc.opened_at is not None,
            "not_opened": lambda cc: cc.opened_at is None,
            "clicked": lambda cc: cc.clicked_at is not None,
            "not_clicked": lambda cc: cc.clicked_at is None,
            "replied": lambda cc: cc.replied_at is not None,
            "not_replied": lambda cc: cc.replied_at is None,
        }

        evaluator = conditions.get(condition_type)
        if evaluator is None:
            logger.warning("Unknown condition type: %s", condition_type)
            return True  # Unknown conditions default to True

        return evaluator(campaign_contact)

    async def send_campaign_email(
        self,
        campaign: Campaign,
        step: CampaignStep,
        contact: Contact,
        campaign_contact: CampaignContact,
        db: AsyncSession,
    ) -> None:
        """Send a campaign email with personalization and tracking.

        Args:
            campaign: The parent Campaign.
            step: The CampaignStep to send.
            contact: The Contact receiving the email.
            campaign_contact: The CampaignContact record.
            db: Async database session.
        """
        # Build variable dict from contact data
        variables = self._build_contact_variables(contact)

        # Personalize subject and body
        subject = self.personalize_content(step.subject or "", contact)
        body_html = self.personalize_content(step.body_html or "", contact)
        body_text = self.personalize_content(step.body_text or step.body_html or "", contact)

        # Select sending account via rotation
        account_ids = campaign.email_account_ids or []
        if isinstance(account_ids, str):
            account_ids = [aid.strip() for aid in account_ids.split(",") if aid.strip()]

        account = await self._sender.rotate_account(account_ids, db)
        if not account:
            logger.warning("No available sending account for campaign %s", campaign.id)
            return

        # Create tracking ID
        tracking_id = await self._tracker.create_tracking_id(
            str(campaign_contact.id), db
        )

        # Send the email
        result = await self._sender.send_email(
            account=account,
            to_email=contact.email,
            subject=subject,
            body_html=body_html,
            body_text=body_text,
            tracking_id=tracking_id,
            campaign_contact_id=str(campaign_contact.id),
        )

        if result["success"]:
            # Update campaign contact
            campaign_contact.status = "sent"
            campaign_contact.sent_at = datetime.now(timezone.utc)
            campaign_contact.last_email_at = datetime.now(timezone.utc)
            campaign_contact.email_account_id = account.id
            campaign_contact.message_id = result.get("message_id")

            # Increment account send count
            await self._sender.increment_sent_count(str(account.id), db)

            # Fire webhook event
            await self._webhooks.fire_event(
                user_id=str(campaign.user_id),
                event_type="email.sent",
                payload={
                    "campaign_id": str(campaign.id),
                    "contact_email": contact.email,
                    "step_number": step.step_number,
                    "message_id": result.get("message_id"),
                },
                db=db,
            )

            logger.info(
                "Campaign email sent: campaign=%s contact=%s step=%d",
                campaign.id, contact.email, step.step_number,
            )
        else:
            logger.error(
                "Campaign email failed: campaign=%s contact=%s error=%s",
                campaign.id, contact.email, result.get("error"),
            )
            # Record as failed but keep active for retry
            campaign_contact.last_error = result.get("error", "")[:500]

        await db.commit()

    def personalize_content(self, template: str, contact: Contact) -> str:
        """Replace template variables and process spintax in content.

        Supports {{firstName}}, {{lastName}}, {{company}}, etc., with
        fallback syntax {{firstName|there}} and spintax {Hi|Hello|Hey}.

        Args:
            template: The template string with placeholders.
            contact: The Contact providing variable values.

        Returns:
            Personalized content string.
        """
        if not template:
            return template

        variables = self._build_contact_variables(contact)
        return self._template.render(template, variables)

    def _build_contact_variables(self, contact: Contact) -> Dict[str, str]:
        """Build a variables dict from a Contact model.

        Args:
            contact: The Contact object.

        Returns:
            Dict mapping variable names to their values.
        """
        variables: Dict[str, str] = {}
        field_map = {
            "firstName": "first_name",
            "lastName": "last_name",
            "email": "email",
            "company": "company",
            "title": "title",
            "city": "city",
            "state": "state",
            "country": "country",
            "website": "website",
            "phone": "phone",
            "industry": "industry",
            "linkedinUrl": "linkedin_url",
        }

        for var_name, attr_name in field_map.items():
            value = getattr(contact, attr_name, None)
            if value:
                variables[var_name] = str(value)

        # Include custom fields if available
        custom_fields = getattr(contact, "custom_fields", None)
        if custom_fields and isinstance(custom_fields, dict):
            for key, value in custom_fields.items():
                if value is not None:
                    variables[key] = str(value)

        return variables

    async def schedule_next_step(
        self,
        campaign: Campaign,
        campaign_contact: CampaignContact,
        current_step: CampaignStep,
        db: AsyncSession,
    ) -> None:
        """Calculate and schedule the next campaign step for a contact.

        Args:
            campaign: The parent Campaign.
            campaign_contact: The CampaignContact record.
            current_step: The CampaignStep just completed.
            db: Async database session.
        """
        next_step_number = (current_step.step_number or 1) + 1

        # Check if a next step exists
        result = await db.execute(
            select(CampaignStep).where(
                CampaignStep.campaign_id == campaign.id,
                CampaignStep.step_number == next_step_number,
            )
        )
        next_step = result.scalar_one_or_none()

        if not next_step:
            # No more steps -- mark as completed
            campaign_contact.status = "completed"
            campaign_contact.is_active = False
            await db.commit()
            return

        # Calculate scheduled time based on delay
        delay_days = getattr(next_step, "delay_days", 0) or 0
        delay_hours = getattr(next_step, "delay_hours", 0) or 0
        delay = timedelta(days=delay_days, hours=delay_hours)

        scheduled_at = datetime.now(timezone.utc) + delay

        # Adjust to campaign timezone if specified
        tz_name = getattr(campaign, "timezone", None)
        if tz_name:
            try:
                tz = ZoneInfo(tz_name)
                local_time = scheduled_at.astimezone(tz)

                # Ensure scheduled time falls within send window
                send_start = getattr(campaign, "send_start_hour", 9) or 9
                send_end = getattr(campaign, "send_end_hour", 17) or 17

                if local_time.hour < send_start:
                    local_time = local_time.replace(hour=send_start, minute=0, second=0)
                elif local_time.hour >= send_end:
                    # Push to next day at start hour
                    local_time = (local_time + timedelta(days=1)).replace(
                        hour=send_start, minute=0, second=0
                    )

                scheduled_at = local_time.astimezone(timezone.utc)
            except (KeyError, Exception):
                logger.warning("Unknown timezone: %s", tz_name)

        campaign_contact.current_step = next_step_number
        campaign_contact.next_step_scheduled_at = scheduled_at
        await db.commit()

    async def handle_ab_testing(
        self,
        campaign: Campaign,
        step_number: int,
        db: AsyncSession,
    ) -> Optional[CampaignStep]:
        """Select A or B variant for A/B testing at a given step.

        If the step has A/B variants, selects one based on 50/50 split or
        the winning variant if enough data has been collected.

        Args:
            campaign: The parent Campaign.
            step_number: The step number to look up.
            db: Async database session.

        Returns:
            The selected CampaignStep, or None if no step exists.
        """
        result = await db.execute(
            select(CampaignStep).where(
                CampaignStep.campaign_id == campaign.id,
                CampaignStep.step_number == step_number,
            ).order_by(CampaignStep.variant.asc())
        )
        variants = result.scalars().all()

        if not variants:
            return None

        if len(variants) == 1:
            return variants[0]

        # Multiple variants (A/B testing)
        # Check if we have enough data to pick a winner
        min_sample = getattr(campaign, "ab_test_min_sample", 50) or 50
        winning_metric = getattr(campaign, "ab_test_metric", "open_rate") or "open_rate"

        variant_stats = []
        for variant in variants:
            # Count sends for this variant
            sent_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == campaign.id,
                    CampaignContact.ab_variant == variant.variant,
                )
            )
            sent_count = sent_result.scalar() or 0

            metric_value = 0.0
            if sent_count > 0:
                if winning_metric == "open_rate":
                    opens_result = await db.execute(
                        select(func.count(CampaignContact.id)).where(
                            CampaignContact.campaign_id == campaign.id,
                            CampaignContact.ab_variant == variant.variant,
                            CampaignContact.opened_at.isnot(None),
                        )
                    )
                    metric_value = (opens_result.scalar() or 0) / sent_count
                elif winning_metric == "click_rate":
                    clicks_result = await db.execute(
                        select(func.count(CampaignContact.id)).where(
                            CampaignContact.campaign_id == campaign.id,
                            CampaignContact.ab_variant == variant.variant,
                            CampaignContact.clicked_at.isnot(None),
                        )
                    )
                    metric_value = (clicks_result.scalar() or 0) / sent_count
                elif winning_metric == "reply_rate":
                    replies_result = await db.execute(
                        select(func.count(CampaignContact.id)).where(
                            CampaignContact.campaign_id == campaign.id,
                            CampaignContact.ab_variant == variant.variant,
                            CampaignContact.replied_at.isnot(None),
                        )
                    )
                    metric_value = (replies_result.scalar() or 0) / sent_count

            variant_stats.append({
                "variant": variant,
                "sent": sent_count,
                "metric": metric_value,
            })

        # If all variants have enough data, pick the winner
        total_sent = sum(vs["sent"] for vs in variant_stats)
        if total_sent >= min_sample * len(variants):
            best = max(variant_stats, key=lambda vs: vs["metric"])
            return best["variant"]

        # Otherwise, 50/50 split
        selected = random.choice(variants)
        return selected

    async def check_schedule_window(self, campaign: Campaign) -> bool:
        """Check if the current time falls within the campaign's sending schedule.

        Considers the campaign's timezone, allowed days of the week, and
        start/end hours.

        Args:
            campaign: The Campaign to check.

        Returns:
            True if sending is allowed right now.
        """
        tz_name = getattr(campaign, "timezone", "UTC") or "UTC"
        try:
            tz = ZoneInfo(tz_name)
        except (KeyError, Exception):
            tz = ZoneInfo("UTC")

        now_local = datetime.now(tz)

        # Check day of week (0=Monday, 6=Sunday)
        allowed_days = getattr(campaign, "send_days", None)
        if allowed_days:
            if isinstance(allowed_days, str):
                allowed_days = [int(d.strip()) for d in allowed_days.split(",") if d.strip()]
            if now_local.weekday() not in allowed_days:
                return False

        # Check time window
        send_start = getattr(campaign, "send_start_hour", 9) or 9
        send_end = getattr(campaign, "send_end_hour", 17) or 17

        if now_local.hour < send_start or now_local.hour >= send_end:
            return False

        return True

    async def complete_campaign(
        self, campaign: Campaign, db: AsyncSession
    ) -> None:
        """Mark a campaign as completed when all contacts are done.

        Args:
            campaign: The Campaign to complete.
            db: Async database session.
        """
        campaign.status = "completed"
        campaign.completed_at = datetime.now(timezone.utc)
        await db.commit()

        # Fire webhook
        await self._webhooks.fire_event(
            user_id=str(campaign.user_id),
            event_type="campaign.completed",
            payload={
                "campaign_id": str(campaign.id),
                "campaign_name": campaign.name,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            },
            db=db,
        )

        logger.info("Campaign %s completed", campaign.id)
