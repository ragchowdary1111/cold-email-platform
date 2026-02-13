"""
Spintax processing utility for cold email content variation.

Supports syntax like {Hello|Hi|Hey} for random variant selection,
including nested spintax: {Hello {World|Earth}|Hi there}.
"""

import re
import random
from typing import List


def process_spintax(text: str) -> str:
    """Process spintax text, randomly selecting one variant from each group.

    Handles nested spintax by processing innermost groups first and working
    outward until no more spintax patterns remain.

    Args:
        text: Input text containing spintax patterns like {A|B|C}.

    Returns:
        Text with all spintax patterns resolved to a single randomly chosen variant.

    Examples:
        >>> process_spintax("{Hello|Hi} there")  # "Hello there" or "Hi there"
        >>> process_spintax("{Good {morning|evening}|Hey}")  # nested support
    """
    if not text:
        return text

    # Pattern matches the innermost {...|...} group (no nested braces inside)
    pattern = re.compile(r"\{([^{}]+)\}")

    # Keep resolving innermost groups until none remain
    max_iterations = 50  # safety guard against malformed input
    iteration = 0
    while pattern.search(text) and iteration < max_iterations:
        text = pattern.sub(_pick_random_variant, text)
        iteration += 1

    return text


def _pick_random_variant(match: re.Match) -> str:
    """Pick a random variant from a spintax match group."""
    options = match.group(1).split("|")
    return random.choice(options).strip()


def get_all_variants(text: str) -> List[str]:
    """Get all possible variants from spintax text.

    Expands every combination of spintax groups to produce the complete
    list of possible output strings.

    Args:
        text: Input text containing spintax patterns.

    Returns:
        List of all possible variant strings.

    Examples:
        >>> get_all_variants("{Hi|Hello} {World|Earth}")
        ['Hi World', 'Hi Earth', 'Hello World', 'Hello Earth']
    """
    if not text:
        return [text] if text is not None else []

    # Find the innermost spintax group
    pattern = re.compile(r"\{([^{}]+)\}")
    match = pattern.search(text)

    if not match:
        return [text]

    options = [opt.strip() for opt in match.group(1).split("|")]
    prefix = text[: match.start()]
    suffix = text[match.end() :]

    variants: List[str] = []
    for option in options:
        # Recursively expand remaining spintax in the combined string
        expanded = get_all_variants(prefix + option + suffix)
        variants.extend(expanded)

    return variants


def count_variants(text: str) -> int:
    """Count total number of possible variants without expanding them all.

    More memory-efficient than len(get_all_variants(text)) for texts
    with many combinations.

    Args:
        text: Input text containing spintax patterns.

    Returns:
        Total number of unique variant strings.
    """
    if not text:
        return 1

    pattern = re.compile(r"\{([^{}]+)\}")
    match = pattern.search(text)

    if not match:
        return 1

    options = [opt.strip() for opt in match.group(1).split("|")]
    prefix = text[: match.start()]
    suffix = text[match.end() :]

    total = 0
    for option in options:
        total += count_variants(prefix + option + suffix)

    return total
