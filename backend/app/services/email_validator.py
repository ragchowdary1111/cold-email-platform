"""
Email validation service with syntax, MX, SMTP, disposable, and catch-all checks.

Provides both single-email and bulk validation with concurrency control.
"""

import asyncio
import logging
import random
import re
import string
from typing import Dict, List, Optional

import aiosmtplib
import dns.resolver

logger = logging.getLogger(__name__)

# Known disposable / temporary email domains
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "tempmail.com", "throwaway.email",
    "yopmail.com", "sharklasers.com", "guerrillamailblock.com", "grr.la",
    "dispostable.com", "mailnesia.com", "trashmail.com", "tempail.com",
    "fakeinbox.com", "maildrop.cc", "10minutemail.com", "temp-mail.org",
    "guerrillamail.info", "guerrillamail.net", "guerrillamail.de",
    "guerrillamail.biz", "spam4.me", "binkmail.com", "safetymail.info",
    "trashmail.me", "trashmail.net", "mailforspam.com", "tempr.email",
    "discard.email", "discardmail.com", "discardmail.de", "mytemp.email",
    "throwam.com", "mohmal.com", "getnada.com", "jetable.org",
    "mailcatch.com", "meltmail.com", "harakirimail.com", "33mail.com",
    "mailnull.com", "spamgourmet.com", "sneakemail.com", "mailexpire.com",
    "tempinbox.com", "incognitomail.org", "mailscrap.com", "tempomail.fr",
    "emailondeck.com", "crazymailing.com", "armyspy.com", "dayrep.com",
    "einrot.com", "fleckens.hu", "gustr.com", "jourrapide.com",
    "rhyta.com", "superrito.com", "teleworm.us",
}

# Role-based email prefixes that are typically distribution lists, not individuals
ROLE_PREFIXES = {
    "admin", "info", "support", "sales", "contact", "help", "office",
    "billing", "abuse", "postmaster", "webmaster", "noreply", "no-reply",
    "marketing", "team", "hr", "careers", "press", "media", "legal",
    "feedback", "enquiries", "hello", "general", "service", "services",
    "newsletter", "subscribe", "unsubscribe", "bounce", "mailer-daemon",
    "security", "compliance", "operations", "ops", "devops", "engineering",
}

# RFC 5322 email regex pattern
_EMAIL_PATTERN = re.compile(
    r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$"
)

# Maximum concurrent validation tasks for bulk operations
MAX_CONCURRENCY = 10


class EmailValidator:
    """Comprehensive email validation with multiple verification layers."""

    def __init__(self, verify_domain: str = "verify.example.com"):
        self._verify_domain = verify_domain
        self._resolver = dns.resolver.Resolver()
        self._resolver.timeout = 5.0
        self._resolver.lifetime = 5.0

    async def validate_email(self, email: str) -> Dict:
        """Run the full email validation pipeline.

        Checks syntax, MX records, SMTP deliverability, disposable domain,
        role-based prefix, and catch-all detection.

        Args:
            email: The email address to validate.

        Returns:
            Dict with keys: valid (bool), email (str), checks (dict of check results),
            score (float 0-1), reason (str).
        """
        email = email.strip().lower()
        checks = {
            "syntax": False,
            "mx": False,
            "smtp": None,  # None = not checked
            "disposable": False,
            "role_based": False,
            "catch_all": None,
        }

        # Step 1: Syntax check
        if not self.check_syntax(email):
            return self._build_result(email, False, checks, 0.0, "Invalid email syntax")
        checks["syntax"] = True

        local_part, domain = email.rsplit("@", 1)

        # Step 2: Disposable check
        if self.is_disposable(domain):
            checks["disposable"] = True
            return self._build_result(email, False, checks, 0.1, "Disposable email domain")

        # Step 3: Role-based check
        if self.is_role_based(local_part):
            checks["role_based"] = True
            # Not invalid, but flag it

        # Step 4: MX record check
        mx_result = await self.check_mx_records(domain)
        checks["mx"] = mx_result["valid"]
        if not mx_result["valid"]:
            return self._build_result(email, False, checks, 0.2, "No valid MX records")

        mx_host = mx_result["records"][0] if mx_result["records"] else None

        # Step 5: SMTP verification
        if mx_host:
            smtp_result = await self.check_smtp(email, mx_host)
            checks["smtp"] = smtp_result.get("valid")

            # Step 6: Catch-all detection
            try:
                catch_all = await self.is_catch_all(domain, mx_host)
                checks["catch_all"] = catch_all
            except Exception:
                checks["catch_all"] = None

        # Calculate score
        score = self._calculate_score(checks)
        reason = self._determine_reason(checks)
        valid = score >= 0.5 and checks["mx"]

        return self._build_result(email, valid, checks, score, reason)

    def check_syntax(self, email: str) -> bool:
        """Check if the email has valid RFC 5322 syntax.

        Args:
            email: The email address string.

        Returns:
            True if syntax is valid.
        """
        if not email or len(email) > 254:
            return False
        if "@" not in email:
            return False

        local_part, _, domain = email.rpartition("@")
        if not local_part or not domain:
            return False
        if len(local_part) > 64:
            return False
        if domain.startswith(".") or domain.endswith("."):
            return False
        if ".." in domain:
            return False

        return bool(_EMAIL_PATTERN.match(email))

    async def check_mx_records(self, domain: str) -> Dict:
        """Query MX records for a domain.

        Args:
            domain: The email domain to check.

        Returns:
            Dict with valid (bool), records (list of hostnames), priority (int).
        """
        try:
            loop = asyncio.get_event_loop()
            answers = await loop.run_in_executor(
                None, lambda: self._resolver.resolve(domain, "MX")
            )
            records = sorted(answers, key=lambda r: r.preference)
            mx_hosts = [str(r.exchange).rstrip(".") for r in records]
            priority = records[0].preference if records else 0

            return {
                "valid": len(mx_hosts) > 0,
                "records": mx_hosts,
                "priority": priority,
            }
        except dns.resolver.NXDOMAIN:
            return {"valid": False, "records": [], "priority": 0}
        except dns.resolver.NoAnswer:
            # Some domains use A records as implicit MX
            try:
                loop = asyncio.get_event_loop()
                answers = await loop.run_in_executor(
                    None, lambda: self._resolver.resolve(domain, "A")
                )
                if answers:
                    return {"valid": True, "records": [domain], "priority": 0}
            except Exception:
                pass
            return {"valid": False, "records": [], "priority": 0}
        except dns.resolver.Timeout:
            return {"valid": False, "records": [], "priority": 0}
        except Exception:
            return {"valid": False, "records": [], "priority": 0}

    async def check_smtp(self, email: str, mx_host: str) -> Dict:
        """Verify email exists via SMTP RCPT TO without sending.

        Connects to the MX server, issues EHLO and RCPT TO, then
        checks the response code to determine validity.

        Args:
            email: The email address to verify.
            mx_host: The MX server hostname to connect to.

        Returns:
            Dict with valid (bool), code (int), message (str).
        """
        try:
            smtp = aiosmtplib.SMTP(hostname=mx_host, port=25, timeout=10)
            await smtp.connect()

            await smtp.ehlo(self._verify_domain)

            # Try STARTTLS if available, but don't fail if unsupported
            try:
                await smtp.starttls()
                await smtp.ehlo(self._verify_domain)
            except (aiosmtplib.SMTPException, Exception):
                pass

            await smtp.execute_command(b"MAIL FROM:", f"<verify@{self._verify_domain}>")
            code, message = await smtp.execute_command(b"RCPT TO:", f"<{email}>")

            await smtp.quit()

            if code == 250:
                return {"valid": True, "code": code, "message": message}
            elif code == 550 or code == 551 or code == 553:
                return {"valid": False, "code": code, "message": message}
            elif code == 450 or code == 451 or code == 452:
                # Greylisting or temporary error -- treat as unknown
                return {"valid": None, "code": code, "message": "Temporary rejection (greylisting)"}
            else:
                return {"valid": None, "code": code, "message": message}

        except aiosmtplib.SMTPConnectError:
            return {"valid": None, "code": 0, "message": "Could not connect to SMTP server"}
        except asyncio.TimeoutError:
            return {"valid": None, "code": 0, "message": "SMTP connection timed out"}
        except Exception as exc:
            return {"valid": None, "code": 0, "message": str(exc)}

    def is_disposable(self, domain: str) -> bool:
        """Check if the domain is a known disposable email provider.

        Args:
            domain: The email domain (lowercase).

        Returns:
            True if disposable.
        """
        return domain.lower() in DISPOSABLE_DOMAINS

    def is_role_based(self, local_part: str) -> bool:
        """Check if the local part is a role-based prefix.

        Args:
            local_part: The part before @ (lowercase).

        Returns:
            True if role-based.
        """
        return local_part.lower() in ROLE_PREFIXES

    async def is_catch_all(self, domain: str, mx_host: str) -> bool:
        """Test if a domain has a catch-all configuration.

        Sends an RCPT TO for a random, non-existent address. If the server
        accepts it, the domain is catch-all.

        Args:
            domain: The email domain.
            mx_host: The MX server hostname.

        Returns:
            True if the domain accepts mail for any address.
        """
        # Generate a random address unlikely to exist
        random_user = "".join(random.choices(string.ascii_lowercase + string.digits, k=20))
        random_email = f"{random_user}@{domain}"

        result = await self.check_smtp(random_email, mx_host)
        return result.get("valid") is True

    async def bulk_validate(self, emails: List[str], db=None) -> List[Dict]:
        """Validate multiple emails concurrently with rate limiting.

        Args:
            emails: List of email addresses to validate.
            db: Optional database session (unused, for interface compatibility).

        Returns:
            List of validation result dicts, one per email.
        """
        semaphore = asyncio.Semaphore(MAX_CONCURRENCY)

        async def _validate_with_limit(addr: str) -> Dict:
            async with semaphore:
                try:
                    return await self.validate_email(addr)
                except Exception as exc:
                    logger.error("Validation failed for %s: %s", addr, exc)
                    return {
                        "valid": False,
                        "email": addr,
                        "checks": {},
                        "score": 0.0,
                        "reason": f"Validation error: {str(exc)}",
                    }

        tasks = [_validate_with_limit(email) for email in emails]
        return await asyncio.gather(*tasks)

    def _calculate_score(self, checks: Dict) -> float:
        """Calculate an overall validity score from individual checks."""
        score = 0.0

        if checks.get("syntax"):
            score += 0.2

        if checks.get("mx"):
            score += 0.3

        smtp = checks.get("smtp")
        if smtp is True:
            score += 0.3
        elif smtp is None:
            score += 0.15  # Unknown SMTP gives partial credit

        if not checks.get("disposable"):
            score += 0.1

        if not checks.get("role_based"):
            score += 0.05

        if checks.get("catch_all") is False:
            score += 0.05  # Not catch-all is slightly better

        return round(min(score, 1.0), 2)

    def _determine_reason(self, checks: Dict) -> str:
        """Generate a human-readable validation reason."""
        if not checks.get("syntax"):
            return "Invalid email syntax"
        if checks.get("disposable"):
            return "Disposable email domain"
        if not checks.get("mx"):
            return "No valid MX records for domain"
        if checks.get("smtp") is False:
            return "Mailbox does not exist"
        if checks.get("role_based"):
            return "Role-based address (may be a distribution list)"
        if checks.get("catch_all"):
            return "Catch-all domain (cannot verify individual mailbox)"
        if checks.get("smtp") is True:
            return "Valid email address"
        return "Email appears valid (limited verification)"

    def _build_result(
        self, email: str, valid: bool, checks: Dict, score: float, reason: str
    ) -> Dict:
        """Build a standardized validation result dict."""
        return {
            "valid": valid,
            "email": email,
            "checks": checks,
            "score": score,
            "reason": reason,
        }
