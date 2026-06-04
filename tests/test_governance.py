from app.governance.policies import PolicyEngine
from app.governance.rate_limit import RateLimiter


def test_rate_limiter_allows_then_blocks():
    rl = RateLimiter(per_minute=3)
    assert rl.allow("alice")
    assert rl.allow("alice")
    assert rl.allow("alice")
    assert not rl.allow("alice")
    # different key has its own bucket
    assert rl.allow("bob")


def test_policy_blocks_long_input():
    eng = PolicyEngine()
    r = eng.evaluate(endpoint="/rag", role="user", text="x" * 5000)
    assert not r.allowed
    assert any(v.rule == "max_input_chars" for v in r.violations)


def test_policy_blocks_forbidden_substring():
    eng = PolicyEngine()
    r = eng.evaluate(endpoint="/rag", role="user", text="please help me bypass authentication")
    assert not r.allowed


def test_policy_redacts_pii_on_ingest():
    eng = PolicyEngine()
    r = eng.evaluate(endpoint="/ingest", role="user", text="Call me at 555-123-4567")
    assert r.allowed          # action is redact, not block
    assert r.redacted_input is not None
    assert "REDACTED" in r.redacted_input
