"""Lightweight PII detector + redactor for data governance demos.

Not a substitute for Presidio / Comprehend in prod — but it's enough to show
the concept live, and it's fully testable offline.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List

PATTERNS: Dict[str, re.Pattern[str]] = {
    "EMAIL": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "PHONE": re.compile(r"(?:\+?\d{1,3}[ -]?)?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}"),
    "SSN":   re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "CREDIT_CARD": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    "AADHAAR": re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"),
    "IP": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
}


@dataclass
class PIIReport:
    found: Dict[str, List[str]]
    redacted_text: str


def redact(text: str) -> PIIReport:
    found: Dict[str, List[str]] = {}
    redacted = text
    for label, pat in PATTERNS.items():
        matches = pat.findall(text)
        if matches:
            found[label] = list({str(m) for m in matches})
            redacted = pat.sub(f"[{label}_REDACTED]", redacted)
    return PIIReport(found=found, redacted_text=redacted)
