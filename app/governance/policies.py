"""YAML-driven policy engine — the 'API governance' module.

Policies live in `app/governance/policies.yaml` and are hot-loadable from the
admin endpoint. Each policy has:

    name      : identifier
    enabled   : on/off
    match     : endpoint / method / role to apply to
    rules     : list of {type, params} — each rule is a pure function
    action    : block | warn | redact

Rule types currently supported (intentionally small, easy to extend):
    max_input_chars     : fail if user text longer than N
    forbidden_substring : fail if any listed substring present
    required_role       : fail if caller role not in list
    block_pii           : fail if any PII detected
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

import yaml

from app.security import pii

POLICY_FILE = Path(__file__).with_name("policies.yaml")


@dataclass
class PolicyViolation:
    policy: str
    rule: str
    action: str
    detail: str


@dataclass
class PolicyResult:
    allowed: bool
    violations: List[PolicyViolation] = field(default_factory=list)
    redacted_input: str | None = None


class PolicyEngine:
    def __init__(self) -> None:
        self._policies: List[Dict[str, Any]] = []
        self.reload()

    def reload(self) -> None:
        if POLICY_FILE.exists():
            self._policies = yaml.safe_load(POLICY_FILE.read_text()) or []
        else:
            self._policies = []

    @property
    def policies(self) -> List[Dict[str, Any]]:
        return self._policies

    def evaluate(self, *, endpoint: str, role: str, text: str) -> PolicyResult:
        violations: List[PolicyViolation] = []
        redacted: str | None = None
        for p in self._policies:
            if not p.get("enabled", True):
                continue
            match = p.get("match", {})
            if match.get("endpoint") not in (None, endpoint):
                continue
            if match.get("role") not in (None, role):
                continue
            for rule in p.get("rules", []):
                rtype = rule.get("type")
                params = rule.get("params", {}) or {}
                if rtype == "max_input_chars":
                    if len(text) > int(params.get("n", 2000)):
                        violations.append(PolicyViolation(p["name"], rtype, p.get("action", "block"), f"len={len(text)}"))
                elif rtype == "forbidden_substring":
                    for s in params.get("values", []):
                        if s.lower() in text.lower():
                            violations.append(PolicyViolation(p["name"], rtype, p.get("action", "block"), f"substr={s}"))
                elif rtype == "required_role":
                    if role not in params.get("values", []):
                        violations.append(PolicyViolation(p["name"], rtype, p.get("action", "block"), f"role={role}"))
                elif rtype == "block_pii":
                    report = pii.redact(text)
                    if report.found:
                        action = p.get("action", "block")
                        violations.append(PolicyViolation(p["name"], rtype, action, f"pii={list(report.found)}"))
                        if action == "redact":
                            redacted = report.redacted_text
        blocking = [v for v in violations if v.action == "block"]
        return PolicyResult(allowed=not blocking, violations=violations, redacted_input=redacted)


_engine: PolicyEngine | None = None


def engine() -> PolicyEngine:
    global _engine
    if _engine is None:
        _engine = PolicyEngine()
    return _engine
