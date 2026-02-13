"""
Webhook delivery service.

Fires webhook events to user-configured endpoints with HMAC-SHA256 signatures,
retry logic with exponential backoff, and automatic disabling after
consecutive failures.
"""

import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.webhook import Webhook, WebhookLog

logger = logging.getLogger(__name__)

# Maximum retries per webhook delivery attempt
MAX_RETRIES = 3

# Backoff multiplier in seconds (retry 1 = 5s, retry 2 = 25s, retry 3 = 125s)
BACKOFF_BASE = 5

# Disable webhook after this many consecutive failures
MAX_CONSECUTIVE_FAILURES = 10

# HTTP timeout for webhook delivery
WEBHOOK_TIMEOUT = 15.0


class WebhookService:
    """Fire webhook events and manage delivery with retries."""

    async def fire_event(
        self,
        user_id: str,
        event_type: str,
        payload: Dict,
        db: AsyncSession,
    ) -> None:
        """Fire a webhook event to all subscribed endpoints for a user.

        Finds all active webhooks that subscribe to the given event type
        and sends the payload to each.

        Args:
            user_id: The user UUID who owns the webhooks.
            event_type: The event type (e.g. "email.sent", "email.opened").
            payload: The event payload dict.
            db: Async database session.
        """
        result = await db.execute(
            select(Webhook).where(
                Webhook.user_id == user_id,
                Webhook.is_active == True,
            )
        )
        webhooks = result.scalars().all()

        for webhook in webhooks:
            # Check if this webhook subscribes to this event type
            subscribed_events = webhook.events or []
            if isinstance(subscribed_events, str):
                subscribed_events = [e.strip() for e in subscribed_events.split(",")]

            # Wildcard "*" subscribes to everything
            if "*" not in subscribed_events and event_type not in subscribed_events:
                continue

            try:
                await self.send_webhook(webhook, event_type, payload, db)
            except Exception as exc:
                logger.error(
                    "Webhook delivery failed for %s (event=%s): %s",
                    webhook.url, event_type, exc,
                )

    async def send_webhook(
        self,
        webhook: Webhook,
        event_type: str,
        payload: Dict,
        db: AsyncSession,
    ) -> None:
        """Send a single webhook with retry and backoff.

        On success, resets the failure counter. On failure, increments it
        and retries up to MAX_RETRIES times. Disables the webhook after
        MAX_CONSECUTIVE_FAILURES consecutive failures.

        Args:
            webhook: The Webhook model instance.
            event_type: The event type string.
            payload: The event payload dict.
            db: Async database session.
        """
        # Build the full event envelope
        event_payload = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "webhook_id": str(webhook.id),
            "data": payload,
        }
        payload_json = json.dumps(event_payload, default=str)

        # Generate signature
        secret = webhook.secret or ""
        signature = self.generate_signature(payload_json, secret)

        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Signature": signature,
            "X-Event-Type": event_type,
            "X-Webhook-ID": str(webhook.id),
            "X-Delivery-ID": str(uuid.uuid4()),
            "User-Agent": "ColdEmailPlatform-Webhook/1.0",
        }

        last_error: Optional[str] = None
        success = False
        status_code: Optional[int] = None
        response_body: Optional[str] = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                async with httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT) as client:
                    response = await client.post(
                        str(webhook.url),
                        content=payload_json,
                        headers=headers,
                    )

                status_code = response.status_code
                response_body = response.text[:1000]

                if 200 <= response.status_code < 300:
                    success = True
                    break
                else:
                    last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                    logger.warning(
                        "Webhook %s returned %d on attempt %d/%d",
                        webhook.url, response.status_code, attempt, MAX_RETRIES,
                    )

            except httpx.TimeoutException:
                last_error = "Request timed out"
                logger.warning(
                    "Webhook %s timed out on attempt %d/%d",
                    webhook.url, attempt, MAX_RETRIES,
                )
            except httpx.ConnectError as exc:
                last_error = f"Connection error: {str(exc)[:200]}"
                logger.warning(
                    "Webhook %s connection error on attempt %d/%d: %s",
                    webhook.url, attempt, MAX_RETRIES, exc,
                )
            except Exception as exc:
                last_error = f"Unexpected error: {str(exc)[:200]}"
                logger.error(
                    "Webhook %s unexpected error on attempt %d/%d: %s",
                    webhook.url, attempt, MAX_RETRIES, exc,
                )

            # Exponential backoff before next retry
            if attempt < MAX_RETRIES:
                import asyncio
                backoff = BACKOFF_BASE ** attempt
                await asyncio.sleep(backoff)

        # Log the delivery attempt
        log_entry = WebhookLog(
            id=uuid.uuid4(),
            webhook_id=webhook.id,
            event_type=event_type,
            payload=event_payload,
            status_code=status_code,
            response_body=response_body,
            success=success,
            error=last_error,
            attempts=min(MAX_RETRIES, MAX_RETRIES if not success else 1),
            created_at=datetime.now(timezone.utc),
        )
        db.add(log_entry)

        # Update webhook failure tracking
        if success:
            webhook.failure_count = 0
            webhook.last_success_at = datetime.now(timezone.utc)
        else:
            webhook.failure_count = (webhook.failure_count or 0) + 1
            webhook.last_error = last_error
            webhook.last_error_at = datetime.now(timezone.utc)

            # Disable after too many consecutive failures
            if webhook.failure_count >= MAX_CONSECUTIVE_FAILURES:
                webhook.is_active = False
                logger.warning(
                    "Webhook %s disabled after %d consecutive failures",
                    webhook.url, webhook.failure_count,
                )

        await db.commit()

    def generate_signature(self, payload: str, secret: str) -> str:
        """Generate HMAC-SHA256 signature for a webhook payload.

        Args:
            payload: The JSON payload string to sign.
            secret: The webhook secret key.

        Returns:
            Hex-encoded HMAC-SHA256 signature string prefixed with "sha256=".
        """
        if not secret:
            return ""

        signature = hmac.new(
            secret.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        return f"sha256={signature}"

    @staticmethod
    def verify_signature(payload: str, secret: str, provided_signature: str) -> bool:
        """Verify that a provided signature matches the expected HMAC.

        Args:
            payload: The JSON payload string.
            secret: The webhook secret key.
            provided_signature: The signature from the X-Webhook-Signature header.

        Returns:
            True if the signature is valid.
        """
        if not secret or not provided_signature:
            return False

        expected = hmac.new(
            secret.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        expected_full = f"sha256={expected}"
        return hmac.compare_digest(expected_full, provided_signature)
