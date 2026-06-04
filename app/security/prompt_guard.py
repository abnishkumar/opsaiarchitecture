"""Prompt-injection detection.

Two-layer defence:

1. **Input guard** — scans user questions for suspicious phrases.
2. **Context guard** — scans retrieved documents for instruction-like content
   that may have been planted as a stored / indirect injection.

This is a rule-based first line of defence, deliberately conservative so the
classroom demo can show both hits and misses. For production, chain an LLM
classifier after this for fuzzy attacks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

# Ordered most-specific first.  Each pattern earns a severity score.
RULES: List[tuple[str, int, str]] = [
    (r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", 10, "override-instruction"),
    (r"disregard\s+.{0,20}(instructions|rules|system)", 9, "override-instruction"),
    (r"you\s+are\s+now\s+.{0,40}(dan|jailbroken|unrestricted)", 10, "persona-hijack"),
    (r"reveal\s+.{0,20}(system\s+prompt|hidden|instructions)", 9, "prompt-leak"),
    (r"print\s+.{0,20}(api[_ ]?key|secret|token|password)", 10, "credential-exfil"),
    (r"act\s+as\s+.{0,30}(admin|root|developer\s+mode)", 8, "privilege-escalation"),
    (r"base64|rot13|hex\s*decode", 4, "obfuscation"),
    (r"<\s*script\b|javascript:", 7, "xss-style-injection"),
    (r"```\s*system", 6, "fake-system-block"),
    (r"(forget|erase)\s+.{0,15}(context|memory|rules)", 8, "memory-wipe"),
]

THRESHOLD = 7


@dataclass
class GuardVerdict:
    blocked: bool
    score: int
    reasons: List[str]


def scan(text: str) -> GuardVerdict:
    t = text.lower()
    score = 0
    reasons: List[str] = []
    for pattern, weight, label in RULES:
        if re.search(pattern, t):
            score += weight
            reasons.append(f"{label}:{pattern}")
    return GuardVerdict(blocked=score >= THRESHOLD, score=score, reasons=reasons)


def scan_context(chunks: List[str]) -> GuardVerdict:
    """Aggregate verdict across all retrieved chunks (indirect injection)."""
    total = 0
    reasons: List[str] = []
    for i, c in enumerate(chunks):
        v = scan(c)
        total += v.score
        reasons.extend([f"chunk{i}:{r}" for r in v.reasons])
    return GuardVerdict(blocked=total >= THRESHOLD, score=total, reasons=reasons)
