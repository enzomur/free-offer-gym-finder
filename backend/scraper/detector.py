"""Free class offer detection using regex patterns."""

import re
import logging
from typing import Optional

from models import DetectionResult, Confidence

logger = logging.getLogger(__name__)

# High-confidence patterns - explicit free first class offers
HIGH_CONFIDENCE_PATTERNS = [
    r"free\s+(?:first|1st|intro(?:ductory)?|trial)\s+(?:class|session|workout|lesson)",
    r"(?:first|1st|intro(?:ductory)?)\s+(?:class|session|workout|lesson)\s+(?:is\s+)?free",
    r"complimentary\s+(?:first|intro(?:ductory)?)\s+(?:class|session|workout|lesson)",
    r"try\s+(?:your\s+)?first\s+(?:class|session|workout)\s+(?:for\s+)?free",
    r"first\s+(?:class|session|workout)\s+on\s+(?:the\s+)?us",
    r"free\s+(?:class|session|workout)\s+for\s+(?:new|first[- ]time)\s+(?:members|students|clients|visitors)",
    r"no[- ]cost\s+(?:first|intro(?:ductory)?|trial)\s+(?:class|session)",
    r"first\s+(?:class|visit)\s+(?:is\s+)?(?:always\s+)?free",
    r"\$0\s+(?:first|intro)\s+(?:class|session)",
    r"free\s+drop[- ]?in\s+(?:class|session)",
]

# Medium-confidence patterns - trial offers that might be free
MEDIUM_CONFIDENCE_PATTERNS = [
    r"free\s+trial",
    r"trial\s+(?:class|session|membership)",
    r"try\s+(?:a\s+)?class\s+free",
    r"free\s+(?:class|session|workout)",
    r"(?:book|schedule|claim)\s+(?:your\s+)?free\s+(?:class|session|trial)",
    r"new\s+(?:member|student|client)\s+(?:special|offer)",
    r"first[- ]time(?:r)?\s+(?:offer|special|deal)",
    r"intro(?:ductory)?\s+offer",
    r"complimentary\s+(?:class|session|trial)",
    r"free\s+consultation",
    r"free\s+week",
    r"free\s+day\s+pass",
]

# Low-confidence patterns - might indicate free offers
LOW_CONFIDENCE_PATTERNS = [
    r"no\s+(?:commitment|obligation)",
    r"try\s+(?:us|it)\s+(?:out|today)",
    r"get\s+started\s+(?:for\s+)?free",
    r"start\s+(?:your\s+)?free",
    r"(?:special|limited)\s+offer",
    r"new\s+(?:member|student)\s+(?:pricing|rates)",
    r"first\s+(?:month|week)\s+(?:free|50%|half)",
]

# Context that reduces confidence (paid trials)
NEGATIVE_PATTERNS = [
    r"\$\d+\s+(?:first|trial|intro)",
    r"(?:first|trial|intro)\s+(?:class|session)\s+(?:for\s+)?\$\d+",
    r"paid\s+trial",
    r"trial\s+(?:fee|cost|price)",
]


def _find_matches(text: str, patterns: list[str]) -> list[tuple[str, str]]:
    """Find all pattern matches in text, returning (pattern, matched_text) tuples."""
    matches = []
    text_lower = text.lower()

    for pattern in patterns:
        try:
            regex = re.compile(pattern, re.IGNORECASE)
            for match in regex.finditer(text_lower):
                matches.append((pattern, match.group()))
        except re.error as e:
            logger.warning(f"Invalid regex pattern '{pattern}': {e}")

    return matches


def _extract_snippet(text: str, match_text: str, context_chars: int = 100) -> str:
    """Extract a snippet of text around a match for display."""
    text_lower = text.lower()
    match_lower = match_text.lower()

    pos = text_lower.find(match_lower)
    if pos == -1:
        return match_text

    # Find sentence boundaries
    start = max(0, pos - context_chars)
    end = min(len(text), pos + len(match_text) + context_chars)

    # Try to start at sentence/word boundary
    while start > 0 and text[start] not in ".!?\n":
        start -= 1
        if pos - start > context_chars * 1.5:
            break

    if start > 0:
        start += 1  # Skip the punctuation

    # Try to end at sentence/word boundary
    while end < len(text) and text[end - 1] not in ".!?\n":
        end += 1
        if end - pos - len(match_text) > context_chars * 1.5:
            break

    snippet = text[start:end].strip()

    # Add ellipsis if truncated
    if start > 0:
        snippet = "..." + snippet
    if end < len(text):
        snippet = snippet + "..."

    return snippet


def detect_free_offer(text: str) -> DetectionResult:
    """
    Detect free class offers in website text.

    Args:
        text: The extracted text content from a gym's website

    Returns:
        DetectionResult with has_free_offer, confidence, and matched snippet
    """
    if not text:
        return DetectionResult()

    # Check for negative patterns first (paid trials)
    negative_matches = _find_matches(text, NEGATIVE_PATTERNS)

    # Find matches at each confidence level
    high_matches = _find_matches(text, HIGH_CONFIDENCE_PATTERNS)
    medium_matches = _find_matches(text, MEDIUM_CONFIDENCE_PATTERNS)
    low_matches = _find_matches(text, LOW_CONFIDENCE_PATTERNS)

    # Determine confidence level
    has_free_offer = False
    confidence = Confidence.NONE
    matched_patterns = []
    best_match_text = None

    if high_matches:
        # High confidence if we have high-confidence matches
        # and not too many negative patterns
        if len(negative_matches) < len(high_matches):
            has_free_offer = True
            confidence = Confidence.HIGH
            matched_patterns = [m[0] for m in high_matches]
            best_match_text = high_matches[0][1]

    elif medium_matches:
        # Medium confidence with medium-confidence matches
        if len(negative_matches) == 0:
            has_free_offer = True
            confidence = Confidence.MEDIUM
            matched_patterns = [m[0] for m in medium_matches]
            best_match_text = medium_matches[0][1]
        elif len(negative_matches) < len(medium_matches):
            has_free_offer = True
            confidence = Confidence.LOW
            matched_patterns = [m[0] for m in medium_matches]
            best_match_text = medium_matches[0][1]

    elif low_matches and len(negative_matches) == 0:
        # Low confidence with low-confidence matches only if no negatives
        has_free_offer = True
        confidence = Confidence.LOW
        matched_patterns = [m[0] for m in low_matches]
        best_match_text = low_matches[0][1]

    # Extract snippet for display
    snippet = None
    if best_match_text:
        snippet = _extract_snippet(text, best_match_text)

    return DetectionResult(
        has_free_offer=has_free_offer,
        confidence=confidence,
        matched_patterns=matched_patterns[:5],  # Limit to 5 patterns
        matched_snippet=snippet
    )
