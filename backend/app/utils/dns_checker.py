"""
DNS record checker for email deliverability diagnostics.

Validates SPF, DKIM, and DMARC records for sending domains, and checks
common email blacklists.
"""

import asyncio
import logging
import re
from typing import Dict, List, Optional

import dns.resolver

logger = logging.getLogger(__name__)

# Common email blacklists to check against
BLACKLISTS: List[str] = [
    "zen.spamhaus.org",
    "bl.spamcop.net",
    "b.barracudacentral.org",
    "dnsbl.sorbs.net",
    "spam.dnsbl.sorbs.net",
    "dnsbl-1.uceprotect.net",
    "cbl.abuseat.org",
    "psbl.surriel.com",
    "dyna.spamrats.com",
    "spam.spamrats.com",
]


class DNSChecker:
    """Check SPF, DKIM, DMARC, and blacklist status for email domains."""

    def __init__(self, timeout: float = 5.0):
        self._timeout = timeout
        self._resolver = dns.resolver.Resolver()
        self._resolver.timeout = timeout
        self._resolver.lifetime = timeout

    async def check_domain_setup(self, domain: str) -> Dict:
        """Run all DNS checks for an email sending domain.

        Args:
            domain: The domain to check (e.g. "example.com").

        Returns:
            Dict with spf, dkim, dmarc sub-dicts and an overall score.
        """
        spf_result, dkim_result, dmarc_result = await asyncio.gather(
            self._run_sync(self.check_spf, domain),
            self._run_sync(self.check_dkim, domain),
            self._run_sync(self.check_dmarc, domain),
        )

        # Calculate overall score (0-100)
        score = 0
        if spf_result.get("valid"):
            score += 35
        if dkim_result.get("valid"):
            score += 35
        if dmarc_result.get("valid"):
            score += 30

        return {
            "domain": domain,
            "spf": spf_result,
            "dkim": dkim_result,
            "dmarc": dmarc_result,
            "score": score,
            "summary": self._generate_summary(spf_result, dkim_result, dmarc_result),
        }

    def check_spf(self, domain: str) -> Dict:
        """Check SPF (Sender Policy Framework) record for a domain.

        Args:
            domain: The domain to check.

        Returns:
            Dict with valid, record, and issues keys.
        """
        result: Dict = {"valid": False, "record": None, "issues": []}

        try:
            answers = self._resolver.resolve(domain, "TXT")
            spf_records = []
            for rdata in answers:
                txt = rdata.to_text().strip('"')
                if txt.startswith("v=spf1"):
                    spf_records.append(txt)

            if not spf_records:
                result["issues"].append("No SPF record found")
                return result

            if len(spf_records) > 1:
                result["issues"].append(
                    "Multiple SPF records found; only one is allowed per RFC 7208"
                )

            record = spf_records[0]
            result["record"] = record

            # Validate the SPF record content
            issues = self._validate_spf_content(record)
            result["issues"] = issues
            result["valid"] = len(issues) == 0

        except dns.resolver.NXDOMAIN:
            result["issues"].append(f"Domain {domain} does not exist")
        except dns.resolver.NoAnswer:
            result["issues"].append("No TXT records found for domain")
        except dns.resolver.Timeout:
            result["issues"].append("DNS query timed out")
        except Exception as exc:
            result["issues"].append(f"DNS query failed: {str(exc)}")

        return result

    def _validate_spf_content(self, record: str) -> List[str]:
        """Validate SPF record content for common issues."""
        issues: List[str] = []

        if "~all" not in record and "-all" not in record:
            if "+all" in record:
                issues.append(
                    "SPF uses +all which allows any server to send (very insecure)"
                )
            elif "?all" in record:
                issues.append(
                    "SPF uses ?all (neutral) which provides no protection"
                )
            else:
                issues.append(
                    "SPF record missing -all or ~all terminator"
                )

        # Count DNS lookups (max 10 per RFC 7208)
        lookup_mechanisms = re.findall(
            r"\b(include:|a:|mx:|ptr:|exists:|redirect=)", record
        )
        if len(lookup_mechanisms) > 10:
            issues.append(
                f"SPF record requires {len(lookup_mechanisms)} DNS lookups "
                f"(maximum is 10 per RFC 7208)"
            )

        return issues

    def check_dkim(self, domain: str, selector: str = "default") -> Dict:
        """Check DKIM (DomainKeys Identified Mail) record.

        Args:
            domain: The domain to check.
            selector: DKIM selector (default: "default"). Common selectors
                      include "default", "google", "selector1", "s1", "k1".

        Returns:
            Dict with valid, record, and selector keys.
        """
        result: Dict = {
            "valid": False,
            "record": None,
            "selector": selector,
            "issues": [],
        }

        # Try common selectors if the default one fails
        selectors_to_try = [selector]
        if selector == "default":
            selectors_to_try.extend(
                ["google", "selector1", "selector2", "s1", "s2", "k1", "mail", "dkim"]
            )

        for sel in selectors_to_try:
            dkim_domain = f"{sel}._domainkey.{domain}"
            try:
                answers = self._resolver.resolve(dkim_domain, "TXT")
                for rdata in answers:
                    txt = rdata.to_text().strip('"')
                    if "v=DKIM1" in txt or "k=rsa" in txt or "p=" in txt:
                        result["record"] = txt
                        result["selector"] = sel
                        result["valid"] = True

                        # Basic validation
                        if "p=" not in txt:
                            result["issues"].append("DKIM record missing public key (p=)")
                            result["valid"] = False
                        elif "p=;" in txt or "p= ;" in txt or txt.endswith("p="):
                            result["issues"].append(
                                "DKIM public key is empty (key has been revoked)"
                            )
                            result["valid"] = False

                        return result
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                continue
            except dns.resolver.Timeout:
                result["issues"].append(f"DNS query timed out for selector '{sel}'")
                continue
            except Exception:
                continue

        result["issues"].append(
            f"No DKIM record found (tried selectors: {', '.join(selectors_to_try)})"
        )
        return result

    def check_dmarc(self, domain: str) -> Dict:
        """Check DMARC (Domain-based Message Authentication) record.

        Args:
            domain: The domain to check.

        Returns:
            Dict with valid, record, policy, and issues keys.
        """
        result: Dict = {
            "valid": False,
            "record": None,
            "policy": None,
            "issues": [],
        }

        dmarc_domain = f"_dmarc.{domain}"
        try:
            answers = self._resolver.resolve(dmarc_domain, "TXT")
            dmarc_records = []
            for rdata in answers:
                txt = rdata.to_text().strip('"')
                if txt.startswith("v=DMARC1"):
                    dmarc_records.append(txt)

            if not dmarc_records:
                result["issues"].append("No DMARC record found")
                return result

            if len(dmarc_records) > 1:
                result["issues"].append("Multiple DMARC records found; only one is allowed")

            record = dmarc_records[0]
            result["record"] = record

            # Extract policy
            policy_match = re.search(r"p=(\w+)", record)
            if policy_match:
                policy = policy_match.group(1).lower()
                result["policy"] = policy
                if policy == "none":
                    result["issues"].append(
                        "DMARC policy is 'none' (monitoring only, no enforcement)"
                    )
                elif policy not in ("quarantine", "reject"):
                    result["issues"].append(f"Unknown DMARC policy: {policy}")
            else:
                result["issues"].append("DMARC record missing p= (policy) tag")

            # Check for rua (aggregate reporting)
            if "rua=" not in record:
                result["issues"].append(
                    "No rua= tag (aggregate reports won't be sent)"
                )

            result["valid"] = len(result["issues"]) == 0 or (
                len(result["issues"]) == 1
                and "monitoring only" in result["issues"][0]
            )

        except dns.resolver.NXDOMAIN:
            result["issues"].append(f"No DMARC record found at {dmarc_domain}")
        except dns.resolver.NoAnswer:
            result["issues"].append("No TXT records found at _dmarc subdomain")
        except dns.resolver.Timeout:
            result["issues"].append("DNS query timed out")
        except Exception as exc:
            result["issues"].append(f"DNS query failed: {str(exc)}")

        return result

    async def check_blacklists(self, domain: str) -> Dict:
        """Check if a domain or its IP is on common email blacklists.

        Args:
            domain: The domain to check.

        Returns:
            Dict with listed (bool), blacklists_checked (int),
            listings (list of blacklist names), and clean (list).
        """
        # Resolve domain to IP first
        ip_address: Optional[str] = None
        try:
            answers = self._resolver.resolve(domain, "A")
            if answers:
                ip_address = str(answers[0])
        except Exception:
            return {
                "listed": False,
                "blacklists_checked": 0,
                "listings": [],
                "clean": [],
                "error": f"Could not resolve IP for {domain}",
            }

        # Reverse the IP for DNSBL queries
        reversed_ip = ".".join(reversed(ip_address.split(".")))

        tasks = [
            self._check_single_blacklist(reversed_ip, bl) for bl in BLACKLISTS
        ]
        results = await asyncio.gather(*tasks)

        listings = []
        clean = []
        for bl_name, is_listed in results:
            if is_listed:
                listings.append(bl_name)
            else:
                clean.append(bl_name)

        return {
            "ip": ip_address,
            "listed": len(listings) > 0,
            "blacklists_checked": len(BLACKLISTS),
            "listings": listings,
            "clean": clean,
        }

    async def _check_single_blacklist(
        self, reversed_ip: str, blacklist: str
    ) -> tuple:
        """Check a single blacklist for the given reversed IP."""
        query = f"{reversed_ip}.{blacklist}"
        try:
            loop = asyncio.get_event_loop()
            await asyncio.wait_for(
                loop.run_in_executor(None, self._resolver.resolve, query, "A"),
                timeout=self._timeout,
            )
            return (blacklist, True)
        except Exception:
            return (blacklist, False)

    async def _run_sync(self, func, *args):
        """Run a synchronous DNS function in an executor."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, func, *args)

    def _generate_summary(
        self, spf: Dict, dkim: Dict, dmarc: Dict
    ) -> str:
        """Generate a human-readable summary of DNS check results."""
        parts = []

        if spf.get("valid"):
            parts.append("SPF: OK")
        else:
            parts.append(f"SPF: FAIL ({'; '.join(spf.get('issues', ['unknown']))})")

        if dkim.get("valid"):
            parts.append(f"DKIM: OK (selector: {dkim.get('selector', 'unknown')})")
        else:
            parts.append(f"DKIM: FAIL ({'; '.join(dkim.get('issues', ['unknown']))})")

        if dmarc.get("valid"):
            parts.append(f"DMARC: OK (policy: {dmarc.get('policy', 'unknown')})")
        else:
            parts.append(f"DMARC: FAIL ({'; '.join(dmarc.get('issues', ['unknown']))})")

        return " | ".join(parts)
